"""Gladiator social interaction (phases 7-9).

Principles honored:
- Conversations are GROUNDED in actual game data: expedition results, combat
  history, infection states, laboratory experiments, memories. Nothing is
  fabricated — every conversation entry carries `grounded_on` references.
- Personality influence comes from EXISTING genome traits (charisma, empathy,
  dominance, cooperation, intelligence) — no invented attributes.
- Social interaction is optional: Simulation calls maybe_converse() with a
  probability roll; gladiators never are forced to talk. Quarantined gladiators
  are excluded from social mixing.
- Relationships evolve from shared events (trust, rivalry, hostility, mentor)
  and persist.

The optional LLM dialogue generator hook (`dialogue_hook`) may be injected but
is never required: the deterministic grounded template engine is the default.
"""
from __future__ import annotations

import random
import time
from typing import Any, Callable, Dict, List, Optional

MAX_SOCIAL_ENTRIES = 500

RELATION_STATES = ("neutral", "friendly", "trusted", "rival", "hostile", "mentor", "dependent")


# ---------------------------------------------------------------- log entry
class SocialLog:
    """Chronological conversation + social-event history, searchable/filterable."""

    def __init__(self):
        self.entries: List[Dict[str, Any]] = []

    def add(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        entry["timestamp"] = entry.get("timestamp") or time.time()
        entry["entry_id"] = len(self.entries) + 1
        self.entries.append(entry)
        del self.entries[:-MAX_SOCIAL_ENTRIES]
        return entry

    def conversation(self, conversation_id: str) -> List[Dict[str, Any]]:
        return [e for e in self.entries if e.get("conversation_id") == conversation_id]

    def for_warrior(self, warrior_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        out = [e for e in self.entries
               if warrior_id in (e.get("participants") or [])
               or any(line.get("speaker_id") == warrior_id for line in e.get("lines", []))]
        return out[-limit:]

    def search(self, query: str, warrior_id: Optional[str] = None,
               topic: Optional[str] = None) -> List[Dict[str, Any]]:
        q = (query or "").lower()
        out = []
        for entry in self.entries:
            if topic and entry.get("topic") != topic:
                continue
            if warrior_id and warrior_id not in (entry.get("participants") or []):
                continue
            if q:
                text = " ".join(line.get("text", "") for line in entry.get("lines", [])).lower()
                if q not in text and q not in (entry.get("topic") or "").lower():
                    continue
            out.append(entry)
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {"entries": self.entries}

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "SocialLog":
        log = cls()
        log.entries = list((data or {}).get("entries") or [])
        return log


# ---------------------------------------------------------------- relationships
class RelationshipMap:
    """Persistent pairwise relationship state between gladiators."""

    def __init__(self):
        self.rels: Dict[str, Dict[str, Dict[str, Any]]] = {}  # a -> b -> state
        self.events: List[Dict[str, Any]] = []

    def _pair(self, a: str, b: str) -> Dict[str, Any]:
        self.rels.setdefault(a, {})
        if b not in self.rels[a]:
            self.rels[a][b] = {"trust": 0, "state": "neutral", "history": [],
                               "shared_events": 0}
        return self.rels[a][b]

    def get(self, a: str, b: str) -> Dict[str, Any]:
        return dict(self._pair(a, b))

    def update(self, a: str, b: str, trust_delta: int = 0, reason: str = "",
               event_ref: Optional[str] = None) -> Dict[str, Any]:
        pair = self._pair(a, b)
        pair["trust"] += trust_delta
        pair["shared_events"] += 1
        if reason:
            pair["history"].append({"trust_delta": trust_delta, "reason": reason,
                                    "event_ref": event_ref, "timestamp": time.time()})
            del pair["history"][:-40]
        pair["state"] = self._derive_state(pair)
        self.events.append({"a": a, "b": b, "trust_delta": trust_delta,
                            "reason": reason, "state": pair["state"], "timestamp": time.time()})
        del self.events[:-300]
        return pair

    @staticmethod
    def _derive_state(pair: Dict[str, Any]) -> str:
        trust = pair["trust"]
        if trust >= 6:
            return "trusted"
        if trust >= 3:
            return "friendly"
        if trust <= -4:
            return "hostile"
        if trust <= -1:
            return "rival"
        return "neutral"

    def mark_mentor(self, mentor_id: str, student_id: str) -> Dict[str, Any]:
        pair = self._pair(mentor_id, student_id)
        pair["state"] = "mentor"
        pair["history"].append({"trust_delta": 0, "reason": "mentor_bond",
                                "timestamp": time.time()})
        return pair

    def snapshot(self, warrior_id: str) -> List[Dict[str, Any]]:
        out = [{"other": other, **state} for other, state in self.rels.get(warrior_id, {}).items()]
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {"rels": self.rels, "events": self.events[-100:]}

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "RelationshipMap":
        mapping = cls()
        mapping.rels = (data or {}).get("rels") or {}
        mapping.events = list((data or {}).get("events") or [])
        return mapping


# ---------------------------------------------------------------- personality
def personality_profile(warrior) -> Dict[str, float]:
    """Personality derived from EXISTING genome traits (no invented attrs)."""
    genome = warrior.genome
    def t(name: str) -> float:
        trait = genome.get_trait(name)
        return trait.value if trait is not None else 0.5
    return {
        "dominance": t("dominance"),
        "empathy": t("empathy"),
        "cooperation": t("cooperation"),
        "charisma": t("charisma"),
        "intelligence": t("intelligence"),
        "aggression": t("aggression") if genome.get_trait("aggression") else 0.5,
    }


def _voice(profile: Dict[str, float], topic: str, rng: random.Random) -> str:
    """Personality-flavored phrasing of a grounded topic (templates only —
    facts always come from the grounded context, never invented)."""
    if profile["dominance"] > 0.65:
        frame = f"{rng.choice(['Listen.', 'Mark my words.', 'I will say this once.'])} "
    elif profile["charisma"] > 0.65:
        frame = f"{rng.choice(['Friend and kin,', 'Hear me.', 'It is worth noting '])} "
    elif profile["intelligence"] > 0.65:
        frame = f"{rng.choice(['The data says ', 'Analysis: ', 'Pattern observed: '])} "
    else:
        frame = ""
    body = {
        "expedition": rng.choice([
            "the last expedition tested us more than expected.",
            "we returned scarred but standing.",
            "the field was harsher than the briefing promised.",
        ]),
        "infection": rng.choice([
            "the sickness stirs in my veins; I feel it changing.",
            "something took hold of me out there. I am not fully myself.",
            "the blood hunger grows. We should watch me.",
        ]),
        "lab": rng.choice([
            "the labs measured me again. The numbers surprised them.",
            "my genome was dissected and rewritten. Progress, at a cost.",
            "the experiment log lists my name beside failures and victories.",
        ]),
        "combat": rng.choice([
            "I remember the blows we exchanged.",
            "the last fight is still burned in me.",
            "steel answered steel. That is all I will say.",
        ]),
        "memory": rng.choice([
            "I do not forget what was done to us.",
            "the past weighs on every step we take.",
        ]),
    }.get(topic, "the ludus is quiet today.")
    return (frame + body).strip()


# ---------------------------------------------------------------- simulator
class SocialSim:
    """Grounded conversation generator. Optional dialogue_hook may replace the
    template engine (e.g. an available local LLM) but is never required."""

    def __init__(self, social_log: Optional[SocialLog] = None,
                 relationships: Optional[RelationshipMap] = None,
                 dialogue_hook: Optional[Callable[[Dict[str, Any]], Optional[str]]] = None):
        self.social_log = social_log or SocialLog()
        self.relationships = relationships or RelationshipMap()
        self.dialogue_hook = dialogue_hook

    # ------------------------------------------------------------- topics
    def grounded_topics(self, warrior, laboratories=None) -> List[Dict[str, Any]]:
        """Collect REAL grounding facts for a warrior (no fabrication)."""
        topics: List[Dict[str, Any]] = []
        stats = getattr(warrior, "statistics", {}) or {}

        expeditions = stats.get("expeditions") or []
        if expeditions:
            last = expeditions[-1]
            topics.append({"topic": "expedition",
                           "ref": {"expedition": last.get("mission"), "success": last.get("success"),
                                   "kills": last.get("kills", 0)},
                           "grounded_on": f"expedition:{last.get('mission')}:{last.get('timestamp')}"})

        infection = {t: r.get("stage") for t, r in (getattr(warrior, "infections", {}) or {}).items()
                     if r.get("stage") != "cleared"}
        if infection:
            topics.append({"topic": "infection", "ref": infection,
                           "grounded_on": f"infection:{','.join(sorted(infection))}"})

        # combat_history is a list of combat events (CombatEngine._record); some
        # legacy paths may store a dict — handle both without fabricating.
        combat_history = stats.get("combat_history") or []
        if isinstance(combat_history, dict):
            combat_history = combat_history.get("deaths", [])
        recent = [d for d in combat_history if isinstance(d, dict) and d.get("damage")]
        if recent:
            last = recent[-1]
            topics.append({"topic": "combat",
                           "ref": {"last_combat": last.get("message"), "damage": last.get("damage")},
                           "grounded_on": f"combat:{last.get('turn')}:{last.get('action')}"})

        lab_id = getattr(warrior, "lab_id", None)
        if laboratories and lab_id:
            lab = laboratories.get(lab_id)
            if lab and lab.history:
                topics.append({"topic": "lab",
                               "ref": {"lab": lab.lab_id, "experiments": len(lab.history)},
                               "grounded_on": f"lab:{lab.lab_id}:{lab.history[-1].get('experiment_id')}"})

        memories = warrior.memory.retrieve(limit=2, min_significance=0.0)[:2]
        if memories:
            topics.append({"topic": "memory",
                           "ref": {"memory_ids": [m.memory_id for m in memories]},
                           "grounded_on": f"memory:{memories[0].memory_id}"})
        return topics

    # ---------------------------------------------------------- conversation
    def maybe_converse(self, warriors: List[Any], rng: random.Random,
                       laboratories=None, chance: float = 0.30) -> Optional[Dict[str, Any]]:
        """Optional social step: roll, pick 2-3 eligible warriors (not
        quarantined), generate a grounded conversation, update relationships.
        Returns the log entry or None when nothing happened."""
        if rng.random() >= chance:
            return None
        eligible = [w for w in warriors if getattr(w, "is_alive", True)
                    and not getattr(w, "requires_containment", False)]
        # Quarantine exclusion is enforced by the caller passing only non-quarantined
        # warriors; double-check via housing flag if present.
        eligible = [w for w in eligible if not getattr(w, "quarantined", False)]
        if len(eligible) < 2:
            return None
        speakers = rng.sample(eligible, min(3, len(eligible)))
        topics: List[Dict[str, Any]] = []
        for speaker in speakers:
            topics.extend(self.grounded_topics(speaker, laboratories))
        if not topics:
            return None  # nothing real to discuss -> no conversation (no fabrication)
        topic = rng.choice(topics)

        conversation_id = f"CONV-{int(time.time())}-{rng.randrange(1000):03d}"
        lines: List[Dict[str, Any]] = []
        for speaker in speakers:
            profile = personality_profile(speaker)
            text = None
            if self.dialogue_hook is not None:
                try:
                    text = self.dialogue_hook({"speaker": speaker.identity.name,
                                               "topic": topic["topic"], "grounding": topic["ref"]})
                except Exception:
                    text = None  # hook failure never breaks the game
            if not text:
                text = _voice(profile, topic["topic"], rng)
            lines.append({"speaker_id": speaker.id, "speaker_name": speaker.identity.name,
                          "text": text, "personality": {k: round(v, 2) for k, v in profile.items()}})
            # Interjections between speakers grounded in the same topic.
            if rng.random() < 0.45:
                other = rng.choice([s for s in speakers if s.id != speaker.id])
                reply = _voice(personality_profile(other), topic["topic"], rng)
                lines.append({"speaker_id": other.id, "speaker_name": other.identity.name,
                              "text": reply,
                              "personality": {k: round(v, 2) for k, v in personality_profile(other).items()}})

        entry = self.social_log.add({
            "conversation_id": conversation_id,
            "topic": topic["topic"],
            "grounded_on": topic["grounded_on"],
            "grounding": topic["ref"],
            "participants": [s.id for s in speakers],
            "participant_names": [s.identity.name for s in speakers],
            "lines": lines,
        })

        # Relationship updates grounded in the same shared topic.
        for i, speaker in enumerate(speakers):
            for other in speakers[i + 1:]:
                delta = 1 if topic["topic"] in ("expedition", "memory") else 0
                if topic["topic"] == "infection" and personality_profile(other)["empathy"] < 0.4:
                    delta = -1  # fear of the infected breeds rivalry
                self.relationships.update(speaker.id, other.id, trust_delta=delta,
                                          reason=f"conversation:{topic['topic']}",
                                          event_ref=conversation_id)
        return entry

    # ------------------------------------------------------ relationship hooks
    def record_shared_expedition(self, team: List[Any], mission: str, success: bool,
                                 deaths: int = 0) -> None:
        """Shared expedition memory: success builds trust, deaths breed grief/rivalry."""
        for i, a in enumerate(team):
            for b in team[i + 1:]:
                if not success and deaths:
                    self.relationships.update(a.id, b.id, trust_delta=-1,
                                             reason=f"expedition_loss:{mission}", event_ref=mission)
                else:
                    self.relationships.update(a.id, b.id, trust_delta=1,
                                             reason=f"expedition:{mission}", event_ref=mission)

    def maybe_mentor(self, senior, junior) -> bool:
        """Mentor bond when a clear level gap shares an expedition."""
        if abs(senior.level - junior.level) >= 3:
            self.relationships.mark_mentor(senior.id if senior.level > junior.level else junior.id,
                                           junior.id if senior.level > junior.level else senior.id)
            return True
        return False