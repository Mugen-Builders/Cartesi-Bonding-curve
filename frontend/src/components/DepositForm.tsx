import React, { useState } from "react";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { useWriteEtherPortalDepositEther } from "../hooks/generated";
import type { Address } from "viem";

interface DepositFormProps {
  dappAddress: string;
  disabled?: boolean;
  onSuccess?: () => void;
}

export const DepositForm: React.FC<DepositFormProps> = ({
  dappAddress,
  disabled = false,
  onSuccess,
}) => {
  const [amountWei, setAmountWei] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const { writeContractAsync: depositEther, isPending } =
    useWriteEtherPortalDepositEther();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    const wei = BigInt(amountWei || "0");
    if (wei <= 0n) {
      setError("Enter a positive amount (in wei)");
      return;
    }
    setLoading(true);
    try {
      await depositEther({
        args: [dappAddress as Address, "0x" as `0x${string}`],
        value: wei,
      });
      setAmountWei("");
      onSuccess?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Deposit failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-3 rounded-lg border border-border bg-card p-4"
    >
      <h3 className="font-semibold">Deposit ETH</h3>
      <p className="text-sm text-muted-foreground">
        Deposit ETH to the dapp so you can buy into bonding curve tokens. Use
        wei (1 ETH = 10^18 wei).
      </p>
      <div>
        <label className="mb-1 block text-sm text-muted-foreground">
          Amount (wei)
        </label>
        <Input
          type="text"
          placeholder="1000000000000000000"
          value={amountWei}
          onChange={(e) => setAmountWei(e.target.value)}
        />
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <Button
        type="submit"
        disabled={disabled || loading || isPending || !dappAddress.trim()}
      >
        {loading || isPending ? "Depositing…" : "Deposit"}
      </Button>
    </form>
  );
};
