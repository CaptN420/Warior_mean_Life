"""Ludus economy: a persistent gold treasury with an atomic transaction ledger.

Design rules (economy brief):
- Gold is an integer; it can never go negative.
- Every mutation (deposit/withdraw) validates BEFORE mutating and appends a
  ledger entry with a running balance — the ledger is the audit trail.
- The ledger is bounded (MAX_LEDGER_ENTRIES) so world.json cannot grow without
  limit; trimmed entries are counted in the summary.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

STARTING_GOLD = 500
MAX_LEDGER_ENTRIES = 1000


class EconomyError(ValueError):
    """Base economy error."""


class InsufficientGoldError(EconomyError):
    """Raised when a withdrawal would make the treasury negative."""


@dataclass
class LudusTreasury:
    """Shared gold treasury for the Ludus, with a persistent transaction ledger."""

    gold: int = 0
    ledger: List[Dict[str, Any]] = field(default_factory=list)
    trimmed: int = 0

    def __post_init__(self):
        if self.gold < 0:
            raise ValueError("Treasury gold cannot be negative")
        self.gold = int(self.gold)

    # ------------------------------------------------------------- mutations
    def deposit(self, amount: int, *, source: str, note: str = "",
                warrior_id: Optional[str] = None, item_id: Optional[str] = None) -> Dict[str, Any]:
        """Add gold atomically; refuses non-positive amounts."""
        amount = int(amount)
        if amount <= 0:
            raise EconomyError("Deposit amount must be positive")
        self.gold += amount
        return self._record("deposit", amount, source, note, warrior_id, item_id)

    def withdraw(self, amount: int, *, source: str, note: str = "",
                 warrior_id: Optional[str] = None, item_id: Optional[str] = None) -> Dict[str, Any]:
        """Remove gold atomically; refuses when it would go negative."""
        amount = int(amount)
        if amount <= 0:
            raise EconomyError("Withdrawal amount must be positive")
        if amount > self.gold:
            raise InsufficientGoldError(
                f"Treasury has {self.gold} gold; withdrawal of {amount} refused")
        self.gold -= amount
        return self._record("withdraw", amount, source, note, warrior_id, item_id)

    def _record(self, kind: str, amount: int, source: str, note: str,
                warrior_id: Optional[str], item_id: Optional[str]) -> Dict[str, Any]:
        entry: Dict[str, Any] = {"kind": kind, "amount": amount, "balance": self.gold,
                                 "source": source, "note": note, "timestamp": time.time()}
        if warrior_id:
            entry["warrior_id"] = warrior_id
        if item_id:
            entry["item_id"] = item_id
        self.ledger.append(entry)
        if len(self.ledger) > MAX_LEDGER_ENTRIES:
            excess = len(self.ledger) - MAX_LEDGER_ENTRIES
            self.ledger = self.ledger[excess:]
            self.trimmed += excess
        return entry

    # --------------------------------------------------------------- reads
    def snapshot(self, recent: int = 100) -> Dict[str, Any]:
        """Serialisable view: current gold + the most recent ledger entries."""
        return {"gold": self.gold, "ledger": self.ledger[-recent:],
                "ledger_total": len(self.ledger), "trimmed": self.trimmed}

    def to_dict(self) -> Dict[str, Any]:
        """Full persistent state for world.json (ledger already bounded)."""
        return {"gold": self.gold, "ledger": [dict(entry) for entry in self.ledger],
                "trimmed": self.trimmed}

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "LudusTreasury":
        """Tolerant restore: missing/corrupt fields fall back to safe defaults."""
        data = data or {}
        try:
            gold = int(data.get("gold", 0))
        except (TypeError, ValueError):
            gold = 0
        ledger = data.get("ledger") if isinstance(data.get("ledger"), list) else []
        treasury = cls(gold=max(0, gold), ledger=[dict(e) for e in ledger if isinstance(e, dict)])
        trimmed = data.get("trimmed", 0)
        treasury.trimmed = int(trimmed) if isinstance(trimmed, int) and trimmed >= 0 else 0
        return treasury