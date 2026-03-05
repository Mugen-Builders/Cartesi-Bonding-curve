import React from "react";
import { Button } from "./ui/button";
import { useReadContract, useWriteContract } from "wagmi";
import { bondingVaultAbi } from "../lib/bondingVaultAbi";

interface ClaimCardProps {
  vaultAddress: string;
  tokenId: string;
  userAddress: string | undefined;
}

/** Match backend: ("bonding_" + token_id).encode().ljust(32, b"\\x00")[:32] → 32 bytes, right-padded with zeros */
function roundIdFromTokenId(tokenId: string): `0x${string}` {
  const prefix = "bonding_" + tokenId;
  const bytes = new TextEncoder().encode(prefix);
  const hex = Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  const padded = (hex + "00".repeat(32)).slice(0, 64);
  return (`0x${padded}`) as `0x${string}`;
}

export const ClaimCard: React.FC<ClaimCardProps> = ({
  vaultAddress,
  tokenId,
  userAddress,
}) => {
  const roundId = roundIdFromTokenId(tokenId);

  const { data: claimableAmount, refetch } = useReadContract({
    address: vaultAddress as `0x${string}`,
    abi: bondingVaultAbi,
    functionName: "claimable",
    args: userAddress ? [roundId, userAddress as `0x${string}`] : undefined,
  });

  const { writeContractAsync: claim, isPending } = useWriteContract();

  const handleClaim = async () => {
    if (!userAddress) return;
    try {
      await claim({
        address: vaultAddress as `0x${string}`,
        abi: bondingVaultAbi,
        functionName: "claim",
        args: [roundId],
      });
      refetch();
    } catch (e) {
      console.error(e);
    }
  };

  const amount = claimableAmount != null ? Number(claimableAmount) : 0;
  const canClaim = amount > 0 && userAddress;

  return (
    <div className="rounded-lg border border-border bg-card p-4">
      <h4 className="mb-2 font-medium">Claim tokens (round {tokenId})</h4>
      <p className="text-sm text-muted-foreground">
        {canClaim
          ? `You can claim ${amount} tokens.`
          : amount === 0 && userAddress
            ? "Nothing to claim for this round."
            : "Connect wallet to see claimable amount."}
      </p>
      <Button
        className="mt-2"
        size="sm"
        disabled={!canClaim || isPending}
        onClick={handleClaim}
      >
        {isPending ? "Claiming…" : "Claim"}
      </Button>
    </div>
  );
}
