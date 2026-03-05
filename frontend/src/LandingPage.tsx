import { useCallback, useMemo, useState } from "react";
import { type Address } from "viem";
import { useAccount } from "wagmi";
import { useWriteInputBoxAddInput } from "./hooks/generated";
import { CreateTokenForm } from "./components/CreateTokenForm";
import { TokenList } from "./components/TokenList";
import { TokenDetail } from "./components/TokenDetail";
import { SimulateForm } from "./components/SimulateForm";
import { DepositForm } from "./components/DepositForm";
import { BuyForm } from "./components/BuyForm";
import { ClaimCard } from "./components/ClaimCard";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import InfoSection from "./InfoSection";
import {
  fetchNotices,
  hexToJson,
  payloadToHex,
  type InputPayload,
} from "./utils/rollup";
import type {
  Token,
  TokenCreatedNotice,
  PriceCurveNotice,
  BondingNotice,
  DepositNotice,
  BuyNotice,
  RoundCompleteNotice,
} from "./types/bonding";
import { Loader2 } from "lucide-react";

const defaultRpcUrl =
  (import.meta.env?.VITE_ROLLUP_RPC_URL as string) || "http://127.0.0.1:6751/rpc";

interface LandingPageProps {
  isConnected: boolean;
}

export default function LandingPage({ isConnected }: LandingPageProps) {
  const { address: userAddress } = useAccount();
  const [dappAddress, setDappAddress] = useState(
    (import.meta.env?.VITE_DAPP_ADDRESS as string) || ""
  );
  const [rpcUrl, setRpcUrl] = useState(defaultRpcUrl);
  const [vaultAddress, setVaultAddress] = useState(
    (import.meta.env?.VITE_VAULT_ADDRESS as string) || ""
  );
  const [tokens, setTokens] = useState<Token[]>([]);
  const [priceCurvesByToken, setPriceCurvesByToken] = useState<
    Record<string, PriceCurveNotice["points"]>
  >({});
  const [selectedToken, setSelectedToken] = useState<Token | null>(null);
  const [showSimulate, setShowSimulate] = useState(false);
  const [showBuy, setShowBuy] = useState(false);
  const [userBalance, setUserBalance] = useState<number>(0);
  const [roundCompleteTokenIds, setRoundCompleteTokenIds] = useState<Set<string>>(new Set());
  const [loadingNotices, setLoadingNotices] = useState(false);
  const [noticesError, setNoticesError] = useState("");

  const { writeContractAsync: addInput, isPending: isInputPending } =
    useWriteInputBoxAddInput();

  const sendInput = useCallback(
    async (payload: InputPayload) => {
      if (!dappAddress.trim()) {
        throw new Error("Enter the DApp address");
      }
      // Structure → JSON string → UTF-8 bytes → hex; backend decodes hex → UTF-8 → json.loads
      await addInput({
        args: [dappAddress.trim() as Address, payloadToHex(payload)],
      });
    },
    [dappAddress, addInput]
  );

  const loadNotices = useCallback(async () => {
    if (!dappAddress.trim()) {
      setNoticesError("Enter the DApp address first");
      return;
    }
    setNoticesError("");
    setLoadingNotices(true);
    try {
      const notices = await fetchNotices(dappAddress.trim(), rpcUrl, 200, 0);
      const decoded: BondingNotice[] = [];
      for (const n of notices) {
        const payloadHex = n.decoded_data?.payload;
        if (!payloadHex) continue;
        try {
          decoded.push(hexToJson<BondingNotice>(payloadHex));
          // console.log(decoded);
        } catch {
          // skip non-JSON notices
        }
      }

      const tokenMap = new Map<string, Token>();
      const curveByToken = new Map<string, PriceCurveNotice["points"]>();

      // Process in order so notice_id ordering is preserved
      const priceCurveNotices = decoded.filter(
        (d): d is PriceCurveNotice => d.type === "price_curve"
      );
      const tokenCreatedNotices = decoded.filter(
        (d): d is TokenCreatedNotice => d.type === "token_created"
      );
      const depositNotices = decoded.filter(
        (d): d is DepositNotice => d.type === "deposit"
      );
      const buyNotices = decoded.filter(
        (d): d is BuyNotice => d.type === "buy"
      );
      const roundCompleteNotices = decoded.filter(
        (d): d is RoundCompleteNotice => d.type === "round_complete"
      );

      if (userAddress) {
        const addr = userAddress.toLowerCase();
        let bal = 0;
        for (const n of depositNotices) {
          if (n.sender?.toLowerCase() === addr) bal += n.value ?? 0;
        }
        for (const n of buyNotices) {
          if (n.sender?.toLowerCase() === addr) bal -= n.deposit_wei ?? 0;
        }
        setUserBalance(bal);
      }
      setRoundCompleteTokenIds(new Set(roundCompleteNotices.map((n) => n.token_id)));

      for (const n of tokenCreatedNotices) {
        tokenMap.set(n.token_id, {
          token_id: n.token_id,
          name: n.name,
          symbol: n.symbol,
          initial_supply: n.initial_supply,
          initial_price: n.initial_price,
          reserve_balance: n.reserve_balance,
        });
      }

      // Group price_curve notices by token_id
      const noticesByToken = new Map<string, PriceCurveNotice[]>();
      for (const n of priceCurveNotices) {
        if (n.points.length === 0) continue;
        const list = noticesByToken.get(n.token_id) ?? [];
        list.push(n);
        noticesByToken.set(n.token_id, list);
      }

      // Per token: sort by notice_id, concatenate points (renumber steps), sum totals
      for (const [tokenId, list] of noticesByToken) {
        list.sort((a, b) => a.notice_id - b.notice_id);

        const concatenated: PriceCurveNotice["points"] = [];
        let accTotalBuys = 0;
        let accTotalSells = 0;
        let lastPrice: number | undefined;
        let lastSupply: number | undefined;
        let lastReserveBalance: number | undefined;

        for (let i = 0; i < list.length; i++) {
          const n = list[i];
          const pointsToAdd = i === 0 ? n.points : n.points.slice(1); // skip duplicate initial for later simulations
          for (const p of pointsToAdd) {
            concatenated.push({ ...p, step: concatenated.length });
          }
          const last = n.points[n.points.length - 1];
          lastPrice = n.price ?? last.price;
          lastSupply = n.supply ?? last.supply;
          lastReserveBalance = n.reserve_balance;
          accTotalBuys += n.total_buys ?? n.points.filter((x) => x.action === "buy").length;
          accTotalSells += n.total_sells ?? n.points.filter((x) => x.action === "sell").length;
        }

        curveByToken.set(tokenId, concatenated);
        const t = tokenMap.get(tokenId);
        if (t) {
          tokenMap.set(tokenId, {
            ...t,
            current_price: lastPrice,
            current_supply: lastSupply,
            current_reserve_balance: lastReserveBalance,
            total_transactions: accTotalBuys + accTotalSells,
            total_buys: accTotalBuys,
            total_sells: accTotalSells,
          });
        }
      }

      setTokens(Array.from(tokenMap.values()));
      setPriceCurvesByToken(Object.fromEntries(curveByToken));
      if (selectedToken && tokenMap.has(selectedToken.token_id)) {
        setSelectedToken(tokenMap.get(selectedToken.token_id)!);
      }
    } catch (err) {
      setNoticesError(err instanceof Error ? err.message : "Failed to load notices");
    } finally {
      setLoadingNotices(false);
    }
  }, [dappAddress, rpcUrl, selectedToken, userAddress]);

  const handleCreateToken = useCallback(
    async (payload: Parameters<typeof sendInput>[0]) => {
      await sendInput(payload);
      setTimeout(loadNotices, 2000);
    },
    [sendInput, loadNotices]
  );

  const handleSimulate = useCallback(
    async (payload: Parameters<typeof sendInput>[0]) => {
      await sendInput(payload);
      setTimeout(loadNotices, 2000);
    },
    [sendInput, loadNotices]
  );

  const handleBuy = useCallback(
    async (payload: Parameters<typeof sendInput>[0]) => {
      await sendInput(payload);
      setTimeout(loadNotices, 2000);
    },
    [sendInput, loadNotices]
  );

  const handleCompleteRound = useCallback(
    async (payload: Parameters<typeof sendInput>[0]) => {
      await sendInput(payload);
      setTimeout(loadNotices, 2000);
    },
    [sendInput, loadNotices]
  );

  const priceCurvePoints = useMemo(() => {
    if (!selectedToken) return [];
    return priceCurvesByToken[selectedToken.token_id] ?? [];
  }, [selectedToken, priceCurvesByToken]);

  return (
    <main className="flex-grow flex flex-col items-center p-6 md:p-8">
      <InfoSection />

      {!isConnected ? (
        <p className="text-muted-foreground">Connect your wallet to continue.</p>
      ) : (
        <div className="w-full max-w-3xl space-y-6">
          <div className="rounded-lg border border-border bg-card p-4 space-y-3">
            <h3 className="font-semibold">Rollup connection</h3>
            <div className="grid gap-2 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-sm text-muted-foreground">
                  DApp address
                </label>
                <Input
                  placeholder="0x..."
                  value={dappAddress}
                  onChange={(e) => setDappAddress(e.target.value)}
                />
              </div>
              <div>
                <label className="mb-1 block text-sm text-muted-foreground">
                  Rollup RPC URL
                </label>
                <Input
                  placeholder="http://127.0.0.1:6751/rpc"
                  value={rpcUrl}
                  onChange={(e) => setRpcUrl(e.target.value)}
                />
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-sm text-muted-foreground">
                  Vault address (optional, for claiming tokens)
                </label>
                <Input
                  placeholder="0x..."
                  value={vaultAddress}
                  onChange={(e) => setVaultAddress(e.target.value)}
                />
              </div>
            </div>
            <Button
              variant="outline"
              onClick={loadNotices}
              disabled={loadingNotices || !dappAddress.trim()}
            >
              {loadingNotices ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading…
                </>
              ) : (
                "Refresh notices"
              )}
            </Button>
            {noticesError && (
              <p className="text-sm text-destructive">{noticesError}</p>
            )}
          </div>

          {userAddress && (
            <div className="rounded-lg border border-border bg-card p-4">
              <p className="text-sm text-muted-foreground">
                Your balance (from notices): <strong>{userBalance.toLocaleString()}</strong> wei
              </p>
            </div>
          )}

          <DepositForm
            dappAddress={dappAddress}
            disabled={!isConnected}
            onSuccess={loadNotices}
          />

          <CreateTokenForm
            onSubmit={handleCreateToken}
            disabled={isInputPending || !dappAddress.trim()}
          />

          <div className="grid gap-6">
            <TokenList
              tokens={tokens}
              selectedTokenId={selectedToken?.token_id ?? null}
              onSelectToken={setSelectedToken}
            />
            <div className="min-w-0 w-full">
              {selectedToken ? (
                <>
                  <TokenDetail
                    token={selectedToken}
                    priceCurvePoints={priceCurvePoints}
                    onSimulate={() => setShowSimulate(true)}
                    onBuy={() => setShowBuy(true)}
                    onCompleteRound={() => {
                      handleCompleteRound({
                        action: "complete_round",
                        token_id: selectedToken.token_id,
                      });
                    }}
                    disabledCompleteRound={isInputPending}
                  />
                  {showSimulate && (
                    <SimulateForm
                      token={selectedToken}
                      onSubmit={handleSimulate}
                      onClose={() => setShowSimulate(false)}
                      disabled={isInputPending}
                    />
                  )}
                  {showBuy && (
                    <BuyForm
                      token={selectedToken}
                      onSubmit={handleBuy}
                      onClose={() => setShowBuy(false)}
                      disabled={isInputPending}
                    />
                  )}
                  {vaultAddress && roundCompleteTokenIds.has(selectedToken.token_id) && (
                    <ClaimCard
                      vaultAddress={vaultAddress}
                      tokenId={selectedToken.token_id}
                      userAddress={userAddress}
                    />
                  )}
                </>
              ) : (
                <div className="flex flex-col items-center justify-center rounded-lg border border-border bg-card p-12 text-center text-muted-foreground">
                  Select a token to see details and price chart
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
