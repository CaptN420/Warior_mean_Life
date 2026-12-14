"""Traceable genome evolution service (master prompt, phase 5).

Rules honored here:
- Original genome identity preserved (original_genome baseline untouched).
- Every mutation recorded with cause, environment, parent version/checksum.
- Lineage list never rewritten by evolution; generation is NOT bumped by
  somatic adaptation (only breeding/evolve() advances generation).
- Failed mutations are recorded, not silently dropped.
- Genome integrity validated after every operation (checksum re-sealed).
- Save/load compatibility: all records are plain dicts inside
  genome.evolution_history, which already persists.

ΔCaptN commands (CHECK GENOME_STABILITY, RUN ANALYZE_GENOME,
RUN ADAPT_VAMPIRE_GENOME, ...) delegate to this service.
"""
from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional

# Evolution modes (SET EVOLUTION_MODE = ...) and mutation priorities
# (SET MUTATION_PRIORITY = ...). Modes bias which traits adapt.
EVOLUTION_MODES = ("ADAPTIVE", "SURVIVAL", "OFFENSIVE", "DEFENSIVE", "METABOLIC", "PRESERVE")
MUTATION_PRIORITIES = ("SURVIVAL", "POWER", "STABILITY", "BALANCE")

# Trait sets per evolution direction. Infection directions map to the
# master prompt's ADAPT_VAMPIRE_GENOME / ADAPT_WEREWOLF_GENOME.
DIRECTION_TRAITS: Dict[str, List[str]] = {
    "survival": ["resilience", "adaptability", "endurance", "instinct"],
    "offensive": ["strength", "agility", "focus", "dominance"],
    "defensive": ["endurance", "agility", "resilience", "instinct"],
    "metabolic": ["reserve", "endurance", "affinity", "control"],
    "resistance": ["resilience", "adaptability", "luck", "instinct"],
    "vampire": ["affinity", "control", "reserve", "agility"],
    "werewolf": ["strength", "agility", "instinct", "speed"],
}

MUTATION_STEP = 0.06          # bounded per-trait shift — never random overwrite
DEFAULT_THRESHOLD = 75.0      # SET EVOLUTION_THRESHOLD default


class GenomeEvolution:
    """Stateless service; deterministic when an rng is supplied."""

    # ------------------------------------------------------------- stability
    def stability(self, warrior) -> float:
        """0..100 genome stability.

        Penalizes trait drift from baseline, failed/successful mutation load,
        active infection severity and cursed heritable spells.
        """
        genome = warrior.genome
        traits = list(genome.traits.values())
        if not traits:
            return 100.0
        drift = sum(abs(t.value - t.baseline) for t in traits) / len(traits)
        history = genome.evolution_history
        failed = sum(1 for e in history if e.get("event") in ("adaptive_mutation", "adaptive_mutation_failed")
                     and (e.get("details") or {}).get("success") is False)
        succeeded = sum(1 for e in history if e.get("event") == "adaptive_mutation"
                        and (e.get("details") or {}).get("success") is True)
        infection_load = sum(float(r.get("severity", 0.0)) * 0.30
                             for r in (getattr(warrior, "infections", {}) or {}).values()
                             if r.get("stage") in {"infected", "mutating", "stable", "exposed", "incubating"})
        cursed = sum(1 for s in genome.heritable_spells if s.get("cursed"))
        value = 100.0 - drift * 120.0 - failed * 2.0 - succeeded * 1.0 \
                - infection_load * 100.0 - cursed * 5.0
        return max(0.0, min(100.0, value))

    # --------------------------------------------------------------- analyze
    def analyze(self, warrior) -> Dict[str, Any]:
        """Full analysis view used by CHECK GENOME / RUN ANALYZE_* commands."""
        genome = warrior.genome
        baseline = {t.name: t.baseline for t in genome.traits.values()}
        drift = {t.name: round(t.value - t.baseline, 3) for t in genome.traits.values()
                 if abs(t.value - t.baseline) >= 0.05}
        candidates = sorted(drift.items(), key=lambda kv: abs(kv[1]), reverse=True)[:5]
        return {
            "warrior_id": warrior.id,
            "genome_version": genome.version,
            "generation": genome.generation,
            "lineage": genome.lineage[-8:],
            "checksum_valid": self._checksum_ok(genome),
            "stability": round(self.stability(warrior), 1),
            "drifted_traits": drift,
            "top_candidates": [{"trait": k, "delta": v} for k, v in candidates],
            "baseline": baseline,
            "evolution_records": len(genome.evolution_history),
            "heritable_spells": [s.get("spell_id") for s in genome.heritable_spells],
            "infections": {t: r.get("stage") for t, r in
                           (getattr(warrior, "infections", {}) or {}).items()
                           if r.get("stage") != "cleared"},
        }

    # ----------------------------------------------------------------- adapt
    def adapt(self, warrior, direction: str, rng: Optional[random.Random] = None,
              threshold: Optional[float] = None, mode: str = "ADAPTIVE",
              priority: str = "BALANCE", environment: str = "unknown",
              cause: Optional[str] = None) -> Dict[str, Any]:
        """Apply a bounded adaptive mutation in `direction`.

        Gated by genome stability >= threshold (else a FAILED record is stored).
        Every attempt records: cause, environment, parent version/checksum,
        per-trait from/to values, success. Lineage and original genome intact.
        """
        rng = rng or random.Random(int(warrior.genome.seed) + warrior.genome.version)
        threshold = DEFAULT_THRESHOLD if threshold is None else float(threshold)
        genome = warrior.genome
        stability = self.stability(warrior)
        parent_version = genome.version
        parent_checksum = genome.checksum

        traits = DIRECTION_TRAITS.get(direction, DIRECTION_TRAITS["survival"])
        record: Dict[str, Any] = {
            "event": "adaptive_mutation",
            "direction": direction,
            "mode": mode,
            "priority": priority,
            "environment": environment,
            "cause": cause or self._infer_cause(warrior, direction),
            "parent_version": parent_version,
            "parent_checksum": parent_checksum,
            "stability_at_attempt": round(stability, 1),
            "threshold": threshold,
            "timestamp": time.time(),
        }

        if stability < threshold:
            record["success"] = False
            record["reason"] = f"stability {stability:.1f}% below threshold {threshold:.0f}%"
            genome.record_evolution("adaptive_mutation_failed", record)
            return record

        changes: Dict[str, Dict[str, float]] = {}
        for name in traits:
            trait = genome.get_trait(name)
            if trait is None:
                continue
            # Adaptive push: positive bias scaled by instability and mutability.
            magnitude = MUTATION_STEP * (0.5 + (100.0 - stability) / 100.0) * max(0.2, trait.mutability)
            delta = rng.uniform(-0.3 * magnitude, magnitude)
            before = trait.value
            trait.value = max(0.0, min(1.0, trait.value + delta))
            if abs(trait.value - before) >= 1e-6:
                changes[name] = {"from": round(before, 3), "to": round(trait.value, 3)}

        record["success"] = bool(changes)
        record["changes"] = changes
        if not changes:
            record["reason"] = "no adaptive change produced"
        genome.record_evolution("adaptive_mutation", record)
        self._revalidate(genome)
        return record

    def stabilize(self, warrior, rng: Optional[random.Random] = None) -> Dict[str, Any]:
        """Stabilization attempt: pulls drifted traits back toward baseline a
        bounded step and reduces infection severity slightly. Always recorded."""
        rng = rng or random.Random(int(warrior.genome.seed) + warrior.genome.version + 7)
        genome = warrior.genome
        changes: Dict[str, Dict[str, float]] = {}
        for trait in genome.traits.values():
            drift = trait.baseline - trait.value
            if abs(drift) >= 0.05:
                pull = max(-MUTATION_STEP, min(MUTATION_STEP, drift * 0.5))
                before = trait.value
                trait.value = max(0.0, min(1.0, trait.value + pull))
                if abs(trait.value - before) >= 1e-6:
                    changes[trait.name] = {"from": round(before, 3), "to": round(trait.value, 3)}
        infection_relief = 0.0
        for record in (getattr(warrior, "infections", {}) or {}).values():
            if record.get("stage") in {"infected", "mutating"} and rng.random() < 0.35:
                record["severity"] = max(0.0, float(record.get("severity", 0.0)) - 0.10)
                infection_relief += 0.10
        entry = {"event": "stabilization", "changes": changes,
                 "infection_relief": round(infection_relief, 2),
                 "stability": round(self.stability(warrior), 1),
                 "parent_version": genome.version, "timestamp": time.time()}
        genome.record_evolution("stabilization", entry)
        self._revalidate(genome)
        return entry

    def reject(self, warrior, trait_names: Optional[List[str]] = None) -> Dict[str, Any]:
        """Mutation rejection: restore named traits (or all drifted traits) to
        baseline, recording the rejection with the rejected values."""
        genome = warrior.genome
        targets = trait_names or [t.name for t in genome.traits.values()
                                  if abs(t.value - t.baseline) >= 0.05]
        rejected: Dict[str, Dict[str, float]] = {}
        for name in targets:
            trait = genome.get_trait(name)
            if trait is None or abs(trait.value - trait.baseline) < 1e-6:
                continue
            rejected[name] = {"from": round(trait.value, 3), "to": round(trait.baseline, 3)}
            trait.value = trait.baseline
        entry = {"event": "mutation_rejected", "rejected": rejected,
                 "parent_version": genome.version, "timestamp": time.time()}
        genome.record_evolution("mutation_rejected", entry)
        self._revalidate(genome)
        return entry

    def preserve(self, warrior) -> Dict[str, Any]:
        """Genome preservation: freeze the current state as the protected
        original baseline (idempotent; never overwrites an existing original)."""
        genome = warrior.genome
        if genome.original_genome:
            return {"event": "genome_preserved", "already_preserved": True,
                    "original_version": genome.original_genome.get("version")}
        snapshot = {
            "version": genome.version,
            "checksum": genome.checksum,
            "traits": {t.name: {"value": t.value, "baseline": t.baseline} for t in genome.traits.values()},
            "preserved_at": time.time(),
        }
        genome.original_genome = snapshot
        entry = {"event": "genome_preserved", "original_version": snapshot["version"],
                 "timestamp": snapshot["preserved_at"]}
        genome.record_evolution("genome_preserved", entry)
        return entry

    def validate(self, warrior) -> Dict[str, Any]:
        """Integrity check exposed to ΔCaptN (RUN VALIDATE_GENOME)."""
        genome = warrior.genome
        ok = self._checksum_ok(genome)
        issues: List[str] = []
        if not ok:
            issues.append("checksum mismatch — genome structure altered outside the evolution service")
        if genome.original_genome and genome.checksum == genome.original_genome.get("checksum"):
            issues.append("genome identical to preserved original (no evolution recorded?)")
        return {"valid": ok and not issues, "issues": issues,
                "version": genome.version, "generation": genome.generation,
                "lineage_length": len(genome.lineage),
                "stability": round(self.stability(warrior), 1)}

    # ------------------------------------------------------------- internals
    def _infer_cause(self, warrior, direction: str) -> str:
        infections = getattr(warrior, "infections", {}) or {}
        if direction == "vampire" and "vampire" in infections:
            return "infection:vampire"
        if direction == "werewolf" and "werewolf" in infections:
            return "infection:werewolf"
        if direction in ("vampire", "werewolf"):
            return f"command:{direction}_adaptation"
        return "environmental"

    def _checksum_ok(self, genome) -> bool:
        return bool(genome.validate())

    def _revalidate(self, genome) -> None:
        """Re-seal the checksum after in-place trait edits so integrity holds.
        record_evolution already bumped version/checksum, but direct trait.value
        edits happened before it in adapt(); recompute deterministically."""
        genome._update_checksum()