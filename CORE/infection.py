"""Biological infection system: vampire and werewolf conditions.

Design rules (master prompt, phases 3-4):
- Infections are persistent conditions stored on the Warrior (dict-based so
  world.json serialization stays trivial and legacy saves load with none).
- Exposure, acquisition, incubation, mutation and stabilization are SEPARATE
  deterministic rolls driven by an injected RNG — being exposed never means
  being infected automatically.
- The Safe Hub blocks natural transmission; quarantine holds transmissible
  carriers. Entering the Safe Hub never cures anything by itself.
- Consequences are real: derived combat modifiers (never genome-trait mutation
  from this module alone) plus step effects (regeneration, blood dependency,
  transformation events). Genome expression changes happen only through the
  traceable GenomeEvolution service (cause recorded, lineage preserved).
"""
from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional

INFECTION_TYPES = ("vampire", "werewolf")

# Ordered progression stages. "stable" is terminal and type-specific in labels.
STAGE_ORDER = ("exposed", "incubating", "infected", "mutating", "stable", "cleared")
LATENT_STAGES = frozenset({"exposed", "incubating"})          # not yet contagious
TRANSMISSIBLE_STAGES = frozenset({"infected", "mutating"})    # quarantine-worthy
SAFE_STAGES = frozenset({"stable", "cleared"})                # Safe Hub eligible

STAGE_LABELS = {
    ("vampire", "stable"): "STABLE_VAMPIRE",
    ("werewolf", "stable"): "STABLE_WEREWOLF",
}

# Symptom table per type/stage — surfaced in the quarantine/hub UI.
SYMPTOMS: Dict[str, Dict[str, List[str]]] = {
    "vampire": {
        "exposed": ["chills", "blood hunger"],
        "incubating": ["pallor", "blood hunger", "sensitivity to light"],
        "infected": ["blood dependency", "night vision", "regeneration"],
        "mutating": ["unstable regeneration", "genome flux", "photophobia"],
        "stable": ["nighttime bonuses", "controlled regeneration"],
        "cleared": [],
    },
    "werewolf": {
        "exposed": ["restless dreams", "heightened senses"],
        "incubating": ["bone ache", "heightened senses", "temper"],
        "infected": ["increased strength", "aggression", "enhanced perception"],
        "mutating": ["uncontrolled transformations", "genome flux", "bestial urges"],
        "stable": ["controlled transformation", "pack instincts"],
        "cleared": [],
    },
}

# Risk levels used by zone profiles (phases 3-4: configurable per zone).
RISK_LEVELS = {"NONE": 0.0, "LOW": 0.08, "MEDIUM": 0.18, "HIGH": 0.32}


def stage_label(infection_type: str, stage: str) -> str:
    return STAGE_LABELS.get((infection_type, stage), stage.upper())


def combat_modifiers(warrior) -> Dict[str, float]:
    """Derived combat modifiers from active infections (NOT genome mutation).

    Vampire: magic/speed edge. Werewolf: strength/defense edge. Latent stages
    (exposed/incubating) give no edge; only infected/mutating/stable count.
    Used by CombatEngine so infections have real gameplay consequences.
    """
    mods = {"strength": 0.0, "magic_power": 0.0, "defense": 0.0, "speed": 0.0}
    for infection_type, record in active_infections(warrior).items():
        severity = float(record.get("severity", 0.0))
        if record.get("stage") not in {"infected", "mutating", "stable"}:
            continue
        if infection_type == "vampire":
            mods["magic_power"] += 6.0 * severity
            mods["speed"] += 0.05 * severity
        elif infection_type == "werewolf":
            mods["strength"] += 0.12 * severity
            mods["defense"] += 0.03 * severity
    return mods


def is_transmissible(infection_type: str, record: Dict[str, Any]) -> bool:
    """A record is contagious only while its stage is infected/mutating."""
    if record.get("stage") in TRANSMISSIBLE_STAGES:
        return True
    return False


def active_infections(warrior) -> Dict[str, Dict[str, Any]]:
    """Live infection records for a warrior (exposed..stable), excluding cleared."""
    records = getattr(warrior, "infections", None) or {}
    return {t: r for t, r in records.items()
            if r.get("stage") and r.get("stage") != "cleared"}


def has_transmissible_infection(warrior) -> bool:
    return any(is_transmissible(t, r) for t, r in active_infections(warrior).items())


def _new_record(infection_type: str, onset: float) -> Dict[str, Any]:
    return {
        "type": infection_type,
        "stage": "exposed",
        "severity": 0.10,
        "onset": onset,
        "exposures": 1,
        "acquisitions_failed": 0,
        "history": [{"event": "exposed", "stage": "exposed", "severity": 0.10,
                     "timestamp": onset}],
    }


def _append_history(record: Dict[str, Any], event: str, stage: str, severity: float) -> None:
    record["history"].append({"event": event, "stage": stage,
                              "severity": round(severity, 3), "timestamp": time.time()})
    del record["history"][:-60]  # bounded per infection


class InfectionSystem:
    """Deterministic exposure/acquisition/progression engine.

    All rolls take an explicit ``rng`` so results are reproducible: the
    ExpeditionManager and Simulation pass their own seeded RNGs.
    """

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.events: List[Dict[str, Any]] = []   # bounded global exposure log

    # ------------------------------------------------------------- resistance
    def resistance(self, warrior) -> float:
        """Genetic + equipment resistance factor in [0, 1]."""
        records = active_infections(warrior)
        # Same-type infection present -> the warrior is already a carrier: immune.
        genome = warrior.genome
        def trait(name: str) -> float:
            t = genome.get_trait(name)
            return t.value if t is not None else 0.5
        base = (0.15 * trait("resilience") + 0.15 * trait("adaptability")
                + 0.10 * trait("endurance") + 0.10 * trait("luck")
                + 0.10 * trait("instinct"))
        protection = min(0.15, max(0.0, warrior.equipment_bonus("defense")) * 0.005)
        return max(0.0, min(1.0, base + protection))

    # --------------------------------------------------------------- exposure
    def exposure_chance(self, warrior, zone_profile: Dict[str, float],
                        enemy_affinity: float = 0.0, action_factor: float = 1.0,
                        infection_type: Optional[str] = None) -> float:
        """Probability that a step in `zone_profile` exposes the warrior.

        zone_profile maps infection type -> base risk (0..1). Enemy affinity
        (0..1) and action factor (>=1, e.g. melee contact or looting remains)
        scale it; resistance and protective equipment reduce it.
        """
        results: Dict[str, float] = {}
        for infection_type in (infection_type,) if infection_type else INFECTION_TYPES:
            records = active_infections(warrior)
            if infection_type in records:
                results[infection_type] = 0.0  # already carrying: no re-exposure
                continue
            base = float(zone_profile.get(infection_type, 0.0))
            resist = self.resistance(warrior)
            chance = base * (1.0 + enemy_affinity) * max(1.0, action_factor) * (1.0 - 0.7 * resist)
            results[infection_type] = max(0.0, min(0.90, chance))
        return results[infection_type] if infection_type else results

    def roll_exposure(self, rng: random.Random, warrior, zone_profile: Dict[str, float],
                      enemy_affinity: float = 0.0, action_factor: float = 1.0,
                      protected: bool = False, context: str = "expedition") -> List[Dict[str, Any]]:
        """Roll exposure for every infection type; returns logged exposure events.

        `protected=True` (Safe Hub) suppresses natural transmission entirely.
        Exposure creates an `exposed` record; acquisition happens later via
        `advance()` — exposure alone never infects.
        """
        events: List[Dict[str, Any]] = []
        if protected:
            return events
        records = getattr(warrior, "infections", None)
        if records is None:
            warrior.infections = {}
            records = warrior.infections
        for infection_type in INFECTION_TYPES:
            if infection_type in records:
                continue  # immune once carrying
            chance = self.exposure_chance(warrior, zone_profile, enemy_affinity, action_factor,
                                          infection_type=infection_type)
            roll = rng.random()
            if roll < chance:
                record = _new_record(infection_type, time.time())
                record["history"][0]["context"] = context
                records[infection_type] = record
                event = {"event": "exposure", "warrior_id": warrior.id,
                         "warrior_name": warrior.identity.name, "type": infection_type,
                         "chance": round(chance, 4), "roll": round(roll, 4),
                         "context": context, "timestamp": time.time()}
                events.append(event)
                self._log(event)
                warrior.statistics.setdefault("exposure_history", []).append(event)
        return events

    # ----------------------------------------------------- stage progression
    def advance(self, rng: random.Random, warrior, context: str = "expedition") -> List[Dict[str, Any]]:
        """Advance every active infection one stage roll. Returns events.

        Separate rolls per transition:
        - exposed -> incubating: acquisition roll (may FAIL; exposure is not
          infection). Two failed acquisitions clear the exposure as resisted.
        - incubating -> infected: takeover roll scaled by severity.
        - infected -> mutating: genome-flux roll scaled by adaptability.
        - mutating -> stable: stabilization roll scaled by resilience.
        """
        events: List[Dict[str, Any]] = []
        records = active_infections(warrior)
        genome = warrior.genome
        def trait(name: str) -> float:
            t = genome.get_trait(name)
            return t.value if t is not None else 0.5
        for infection_type, record in records.items():
            stage = record.get("stage", "exposed")
            severity = float(record.get("severity", 0.1))
            if stage == "exposed":
                # Acquisition roll: exposure did not automatically infect.
                acq = max(0.05, min(0.80, 0.35 + 0.30 * severity - 0.40 * self.resistance(warrior)))
                if rng.random() < acq:
                    record["stage"] = "incubating"
                    record["severity"] = min(1.0, severity + 0.05)
                    self._append(record, "acquisition", "incubating", record["severity"], rng, warrior, context)
                    events.append(self._event(warrior, record, "acquisition", context))
                else:
                    record["acquisitions_failed"] = int(record.get("acquisitions_failed", 0)) + 1
                    if record["acquisitions_failed"] >= 2:
                        record["stage"] = "cleared"
                        self._append(record, "resisted", "cleared", severity, rng, warrior, context)
                        events.append(self._event(warrior, record, "resisted", context))
                    else:
                        events.append(self._event(warrior, record, "acquisition_failed", context))
            elif stage == "incubating":
                takeover = max(0.10, min(0.85, 0.40 + 0.30 * severity))
                if rng.random() < takeover:
                    record["stage"] = "infected"
                    record["severity"] = min(1.0, severity + 0.15)
                    self._append(record, "infection", "infected", record["severity"], rng, warrior, context)
                    events.append(self._event(warrior, record, "infection", context))
            elif stage == "infected":
                flux = max(0.05, min(0.60, 0.25 + 0.35 * trait("adaptability")))
                if rng.random() < flux:
                    record["stage"] = "mutating"
                    record["severity"] = min(1.0, severity + 0.10)
                    self._append(record, "mutation", "mutating", record["severity"], rng, warrior, context)
                    events.append(self._event(warrior, record, "mutation", context))
            elif stage == "mutating":
                stabilize = max(0.10, min(0.80, 0.30 + 0.40 * trait("resilience")))
                if rng.random() < stabilize:
                    record["stage"] = "stable"
                    record["severity"] = min(1.0, severity + 0.05)
                    self._append(record, "stabilization", "stable", record["severity"], rng, warrior, context)
                    events.append(self._event(warrior, record, "stabilization", context))
        return events

    def treat(self, warrior, infection_type: str, success: bool = True,
              context: str = "treatment") -> Dict[str, Any]:
        """Explicit treatment (quarantine care, cleanse spells). Clears infection."""
        record = (getattr(warrior, "infections", {}) or {}).get(infection_type)
        if record is None:
            return {"event": "treatment", "type": infection_type, "applied": False,
                    "reason": "no such infection"}
        if success:
            record["stage"] = "cleared"
            self._append(record, "treated", "cleared", float(record.get("severity", 0.0)),
                         self.rng, warrior, context)
        return {"event": "treatment", "type": infection_type, "applied": bool(success),
                "stage": record["stage"], "timestamp": time.time()}

    def _append(self, record, event, stage, severity, rng, warrior, context):
        _append_history(record, event, stage, severity)

    def _event(self, warrior, record, kind, context):
        return {"event": kind, "warrior_id": warrior.id,
                "warrior_name": warrior.identity.name, "type": record["type"],
                "stage": record["stage"], "severity": round(float(record.get("severity", 0.0)), 3),
                "context": context, "timestamp": time.time()}

    def _log(self, event):
        self.events.append(event)
        del self.events[:-200]

    # ---------------------------------------------------------- consequences
    def combat_modifiers(self, warrior) -> Dict[str, float]:
        """Derived combat modifiers from active infections (NOT genome mutation).

        Vampire: regeneration handled in step effects; here magic/night edge.
        Werewolf: strength/perception/aggression edge.
        """
        return combat_modifiers(warrior)

    def step_effects(self, warrior, rng: random.Random, night: bool = False) -> Dict[str, Any]:
        """Per-step biological effects: vampire regeneration + blood dependency,
        werewolf transformation events. Returns a summary for logging/UI."""
        summary: Dict[str, Any] = {"regen": 0.0, "stamina_drain": 0.0, "transformed": False,
                                   "night_bonus": False}
        for infection_type, record in active_infections(warrior).items():
            stage = record.get("stage")
            severity = float(record.get("severity", 0.0))
            if stage not in {"infected", "mutating", "stable"}:
                continue
            if infection_type == "vampire":
                if stage == "stable" or rng.random() < 0.5:
                    healed = warrior.recover_health(2.0 * severity) if hasattr(warrior, "recover_health") else 0.0
                    summary["regen"] += 2.0 * severity
                if severity > 0.5 and stage != "stable":
                    warrior.stamina = max(0.0, warrior.stamina - 3.0 * severity)  # blood dependency
                    summary["stamina_drain"] += 3.0 * severity
                if night:
                    summary["night_bonus"] = True
            elif infection_type == "werewolf":
                if stage in {"mutating", "stable"} and rng.random() < 0.15 * (1.0 + severity):
                    summary["transformed"] = True  # transformation event: combat burst
        return summary

    def transformation_bonus(self, warrior) -> float:
        """Damage multiplier bonus while a werewolf transformation is active."""
        for infection_type, record in active_infections(warrior).items():
            if infection_type == "werewolf" and record.get("stage") in {"mutating", "stable"}:
                if warrior.statistics.get("transformed_this_step"):
                    return 0.5 * float(record.get("severity", 0.0)) + 0.25
        return 0.0

    # ------------------------------------------------------------- snapshots
    def snapshot(self, warrior) -> Dict[str, Any]:
        """UI/API view: per-infection stage, severity, symptoms, containment."""
        out: Dict[str, Any] = {}
        for infection_type, record in (getattr(warrior, "infections", {}) or {}).items():
            stage = record.get("stage", "exposed")
            out[infection_type] = {
                "type": infection_type,
                "stage": stage,
                "stage_label": stage_label(infection_type, stage),
                "severity": round(float(record.get("severity", 0.0)), 3),
                "transmissible": is_transmissible(infection_type, record),
                "symptoms": SYMPTOMS.get(infection_type, {}).get(stage, []),
                "onset": record.get("onset"),
                "exposures": int(record.get("exposures", 1)),
                "history": record.get("history", [])[-20:],
            }
        return out