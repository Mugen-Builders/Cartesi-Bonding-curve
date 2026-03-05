import React, { useState } from "react";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import type { Token } from "../types/bonding";

interface BuyFormProps {
  token: Token;
  onSubmit: (payload: {
    action: "buy";
    token_id: string;
    amount: number;
  }) => Promise<void>;
  onClose: () => void;
  disabled?: boolean;
}

export const BuyForm: React.FC<BuyFormProps> = ({
  token,
  onSubmit,
  onClose,
  disabled = false,
}) => {
  const [amount, setAmount] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    const num = Number(amount);
    if (num <= 0 || !Number.isFinite(num)) {
      setError("Enter a positive amount");
      return;
    }
    setLoading(true);
    try {
      await onSubmit({
        action: "buy",
        token_id: token.token_id,
        amount: num,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Buy failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-lg border border-border bg-card p-5 shadow-lg">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold">Buy token</h3>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
        <p className="mb-4 text-sm text-muted-foreground">
          Token: {token.name || token.symbol || token.token_id}. Your balance
          (ETH) will be debited by the curve cost for this amount.
        </p>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1 block text-sm text-muted-foreground">
              Amount to buy
            </label>
            <Input
              type="number"
              min={0.01}
              step={0.01}
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="e.g. 10"
            />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <div className="flex gap-2">
            <Button type="submit" disabled={disabled || loading}>
              {loading ? "Buying…" : "Buy"}
            </Button>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
};
