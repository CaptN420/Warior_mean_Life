"""GenomeDiscoverySandbox — the isolated research/farm engine.

This is the heart of the **Genome Discovery** mode. It is deliberately isolated
from the live game:

* It owns its own ``Simulation`` instance for evaluation (never the global ``sim``).
* It persists discovered genomes to its own storage file, separate from
  ``world.json``.
* It never reads or writes the Ludus roster, the Shared Vault, or the live world.

The single controlled bridge back to the real game is an explicit import of a
discovered genome into the Ludus, wired in ``main.py`` (``/api/genome-discovery/
import-to-ludus``). That route is the only place AI research output crosses into
the real game, and it is gated behind an explicit player action.

Genomes are proposed by an LLM (OpenAI-compatible: LM Studio or OpenRouter) when
one is configured and reachable. When the LLM is offline/unconfigured the sandbox
raises :class:`LLMUnavailable`; the deterministic offline generator only runs when
explicitly opted in (``deterministic=True``) — never as a silent fallback.
"""
from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from CORE.genome.raid_traits import build_raid_genome, raid_trait_names
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.warrior import Warrior
from CORE.transfer.raid_warrior import validate_raid_program, RaidWarriorError
from INTERPRETER.command_reference import EXAMPLES
from simulate import Simulation

from .llm_client import LLMClient, LLMError, extract_json, resolve_llm_from_env

# Archetypes cycled by the deterministic generator, each paired with a valid
# ΔCaptN behavior program template from the command reference.
_DETERMINISTIC_ARCHETYPES = ("adaptive", "guardian", "scout", "raider", "tactician")
_PROGRAM_FOR_ARCHETYPE = {
    "adaptive": EXAMPLES["adaptive"],
    "guardian": EXAMPLES["guardian"],
    "scout": EXAMPLES["scout"],
    "raider": EXAMPLES["raider"],
    "tactician": EXAMPLES["adaptive"],
}

# Deterministic trait boosts per archetype (0-100 scale, added to a base of 50).
_DETERMINISTIC_BOOSTS = {
    "adaptive": {"agility": 12, "adaptability": 14, "intelligence": 8},
    "guardian": {"endurance": 16, "robustness": 14, "cooperation": 10},
    "scout": {"agility": 16, "perception": 14, "speed": 10},
    "raider": {"strength": 12, "opportunism": 12, "loot_greed": 10},
    "tactician": {"intelligence": 16, "analysis": 14, "focus": 10},
}

_ISOLATION_MARKER = "genome_discovery"


class SandboxError(RuntimeError):
    """Raised when a discovery operation cannot proceed."""


class LLMUnavailable(SandboxError):
    """Raised when the LLM is offline/unconfigured AND deterministic mode is not enabled.

    The mode never silently substitutes deterministic genomes for a failed LLM:
    either the player enables the deterministic option, or they get a clear error.
    """


@dataclass
class DiscoveredGenome:
    """One machine-produced genome discovered by the research sandbox."""

    genome_id: str
    name: str
    archetype: str
    trait_spec: Dict[str, float]          # 0-100 scale
    behavior_program: str
    source: str                            # "llm" | "deterministic"
    seed: int
    generation: int = 0
    genome_valid: bool = False
    program_valid: bool = False
    validation_issues: List[str] = field(default_factory=list)
    evaluation: Dict[str, Any] = field(default_factory=dict)
    discovered_at: float = field(default_factory=time.time)
    isolation: str = _ISOLATION_MARKER     # marker: came from the isolated mode

    def to_dict(self) -> Dict[str, Any]:
        return {
            "genome_id": self.genome_id, "name": self.name, "archetype": self.archetype,
            "trait_spec": self.trait_spec, "behavior_program": self.behavior_program,
            "source": self.source, "seed": self.seed, "generation": self.generation,
            "genome_valid": self.genome_valid, "program_valid": self.program_valid,
            "validation_issues": self.validation_issues, "evaluation": self.evaluation,
            "discovered_at": self.discovered_at, "isolation": self.isolation,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DiscoveredGenome":
        return cls(
            genome_id=data.get("genome_id", ""), name=data.get("name", ""),
            archetype=data.get("archetype", ""), trait_spec=data.get("trait_spec", {}) or {},
            behavior_program=data.get("behavior_program", ""), source=data.get("source", "deterministic"),
            seed=int(data.get("seed", 0)), generation=int(data.get("generation", 0)),
            genome_valid=bool(data.get("genome_valid", False)),
            program_valid=bool(data.get("program_valid", False)),
            validation_issues=list(data.get("validation_issues", []) or []),
            evaluation=data.get("evaluation", {}) or {},
            discovered_at=float(data.get("discovered_at", time.time())),
            isolation=data.get("isolation", _ISOLATION_MARKER),
        )

    def summary(self) -> Dict[str, Any]:
        """Compact view for the UI / API listing."""
        return {
            "genome_id": self.genome_id, "name": self.name, "archetype": self.archetype,
            "source": self.source, "genome_valid": self.genome_valid,
            "program_valid": self.program_valid,
            "trait_spec": self.trait_spec, "evaluation": self.evaluation,
            "discovered_at": self.discovered_at, "isolation": self.isolation,
        }


class GenomeDiscoverySandbox:
    """Isolated research sandbox that farms and evaluates machine-produced genomes."""

    def __init__(self, storage_path: Optional[str] = None, llm: Optional[LLMClient] = None,
                 seed: int = 420, max_eval_steps: int = 20):
        project_root = Path(__file__).resolve().parent.parent
        data_dir = Path(os.environ.get("WARRIOR_DATA_DIR", str(project_root / "data")))
        self.storage_path = Path(storage_path) if storage_path else \
            data_dir / "genome_discovery" / "discovered_genomes.json"
        self.llm = llm if llm is not None else resolve_llm_from_env()
        self.seed = int(seed)
        self.max_eval_steps = int(max_eval_steps)
        self.discovered: List[DiscoveredGenome] = []
        self._counter = 0
        self.load()

    # -- status -------------------------------------------------------------
    def status(self) -> Dict[str, Any]:
        """Report provider config + isolation facts (no live game state touched)."""
        return {
            "mode": "Genome Discovery",
            "isolation": _ISOLATION_MARKER,
            "provider": self.llm.provider,
            "model": self.llm.model,
            "base_url": self.llm.base_url,
            "llm_configured": self.llm.configured,
            "deterministic_option": True,  # available as an explicit opt-in, not a fallback
            "storage_path": str(self.storage_path),
            "discovered_count": len(self.discovered),
            "note": ("Isolated research mode. The LLM is the primary path; the "
                     "deterministic generator is an explicit option. Discovered genomes "
                     "never enter the live world except via the explicit import-to-ludus bridge."),
        }

    # -- discovery ----------------------------------------------------------
    def discover(self, brief: str = "", count: int = 1, provider: Optional[str] = None,
                 deterministic: bool = False) -> List[DiscoveredGenome]:
        """Farm ``count`` genomes.

        The LLM is the primary path. ``deterministic`` is an explicit OPTION: when
        True the offline generator is used instead of the LLM. When False and the
        LLM is offline/unconfigured, :class:`LLMUnavailable` is raised — the mode
        never silently substitutes deterministic genomes for a failed LLM.
        """
        count = max(1, min(int(count), 50))
        results: List[DiscoveredGenome] = []
        for _ in range(count):
            if deterministic:
                proposal = self._deterministic_proposal()
            else:
                proposal = self._propose_llm(brief, provider)
            record = self._build_and_evaluate(proposal)
            self.discovered.append(record)
            self._counter += 1
            results.append(record)
        self.save()
        return results

    def _client_for(self, provider: Optional[str]) -> LLMClient:
        if provider and provider.lower() != "none":
            # Honor an explicit per-request provider override.
            from .llm_client import PROVIDERS
            preset = PROVIDERS.get(provider.lower(), {})
            return LLMClient(provider=provider.lower(), base_url=preset.get("base_url"),
                             model=preset.get("model"))
        return self.llm

    def _propose_llm(self, brief: str, provider: Optional[str]) -> Dict[str, Any]:
        """Get one genome proposal from the LLM.

        Raises :class:`LLMUnavailable` when the LLM is not configured, is
        unreachable, or returns no usable genome. There is NO silent deterministic
        fallback — deterministic generation only happens when explicitly requested.
        """
        client = self._client_for(provider)
        if not client.configured:
            raise LLMUnavailable(
                "LLM not configured. Set GENOME_DISCOVERY_LLM_* environment variables "
                "(provider/base URL/model/API key), or enable the deterministic option.")
        try:
            raw = client.chat(self._prompt(brief))
        except LLMError as exc:
            raise LLMUnavailable(f"LLM offline/unreachable: {exc}") from exc
        parsed = extract_json(raw)
        proposal = self._normalize_llm_proposal(parsed)
        if proposal is None:
            raise LLMUnavailable("LLM returned no usable genome proposal.")
        proposal["source"] = "llm"
        return proposal

    def _prompt(self, brief: str) -> List[Dict[str, str]]:
        trait_list = ", ".join(raid_trait_names())
        example = EXAMPLES["guardian"]
        system = (
            "You are a warrior-genome researcher for a deterministic 2D combat simulation. "
            "Propose warrior genomes as STRICT JSON. Never include prose, only the JSON object."
        )
        user = (
            "Propose ONE warrior genome as a JSON object with exactly these keys:\n"
            '{\n'
            '  "name": "<short uppercase name>",\n'
            '  "archetype": "adaptive|guardian|scout|raider|tactician",\n'
            '  "traits": {"<trait>": <0-100 integer>, ...},\n'
            '  "behavior_program": "<a ΔCaptN program as a single string>"\n'
            "}\n"
            f"Valid trait names: {trait_list}.\n"
            "Trait values are on a 0-100 scale.\n"
            "The behavior_program must be VALID ΔCaptN. Strict syntax rules:\n"
            "- One instruction per line. NEVER use semicolons to join instructions.\n"
            "- Sections are labels on their own line ending with ':' (e.g. 'PERCEPTION:', 'STRATEGY:').\n"
            "- Instructions are 'RUN <OP>', 'IF <condition> THEN', 'ELSE', 'END', 'JUMP <LABEL>', 'SET <var> = <value>'.\n"
            "- Every branch must end with an action op (ATTACK/APPROACH/MAGIC/RETREAT/BLOCK/DODGE).\n"
            "- Variables in conditions: health_percent, enemy_distance, enemy_health, stamina, mana, under_attack.\n"
            "Here is a complete VALID example program (copy this structure exactly):\n"
            "```\n" + example + "\n```\n"
            + (f"Research brief: {brief}\n" if brief else "")
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _normalize_llm_proposal(self, parsed: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not parsed:
            return None
        traits = parsed.get("traits")
        if not isinstance(traits, dict) or not traits:
            return None
        name = str(parsed.get("name") or "").strip().upper() or "DISCOVERED"
        archetype = str(parsed.get("archetype") or "adaptive").strip().lower()
        if archetype not in _DETERMINISTIC_ARCHETYPES:
            archetype = "adaptive"
        program = str(parsed.get("behavior_program") or "").strip()
        if not program:
            program = _PROGRAM_FOR_ARCHETYPE[archetype]
        # Clamp trait values to 0-100.
        clean_traits = {}
        for key, value in traits.items():
            try:
                clean_traits[str(key)] = max(0.0, min(100.0, float(value)))
            except (TypeError, ValueError):
                continue
        if not clean_traits:
            return None
        return {"name": name, "archetype": archetype, "traits": clean_traits,
                "behavior_program": program}

    def _deterministic_proposal(self) -> Dict[str, Any]:
        """Offline generator: deterministic, diverse genomes with valid programs."""
        rng = random.Random(self.seed + self._counter)
        archetype = _DETERMINISTIC_ARCHETYPES[self._counter % len(_DETERMINISTIC_ARCHETYPES)]
        spec = {name: 50.0 for name in raid_trait_names()}
        for trait, boost in _DETERMINISTIC_BOOSTS.get(archetype, {}).items():
            if trait in spec:
                spec[trait] = min(100.0, spec[trait] + boost + rng.uniform(-4.0, 4.0))
        name = f"DISC_{archetype.upper()}_{self._counter:03d}"
        return {"name": name, "archetype": archetype, "traits": spec,
                "behavior_program": _PROGRAM_FOR_ARCHETYPE[archetype], "source": "deterministic"}

    # -- build + validate + evaluate ---------------------------------------
    def _build_and_evaluate(self, proposal: Dict[str, Any]) -> DiscoveredGenome:
        seed = self.seed + self._counter
        name = proposal["name"]
        archetype = proposal["archetype"]
        trait_spec = proposal["traits"]
        program = proposal["behavior_program"]
        source = proposal.get("source", "deterministic")

        record = DiscoveredGenome(
            genome_id=f"GD-{seed}-{self._counter:04d}", name=name, archetype=archetype,
            trait_spec=trait_spec, behavior_program=program, source=source, seed=seed,
        )

        # 1) Build + validate the genome.
        try:
            genome = build_raid_genome(trait_spec, seed=seed, generation=0)
        except Exception as exc:
            record.validation_issues.append(f"genome build failed: {exc}")
            return record
        if not genome.validate():
            record.validation_issues.append("genome checksum invalid")
            return record
        record.genome_valid = True

        # 2) Build the warrior + validate the behavior program against the real interpreter.
        try:
            warrior = Warrior(create_warrior_id(name.upper(), seed), genome, WarriorMemory(),
                              behavior_program=program)
        except Exception as exc:
            record.validation_issues.append(f"warrior build failed: {exc}")
            return record
        try:
            validate_raid_program(program, warrior)
            record.program_valid = True
        except RaidWarriorError as exc:
            record.validation_issues.append(f"program invalid: {exc}")
            # Keep the genome discoverable even if the program is rejected.
            return record

        # 3) Evaluate in an ISOLATED simulation (never the live game).
        record.evaluation = self._evaluate(warrior)
        return record

    def _evaluate(self, warrior: Warrior) -> Dict[str, Any]:
        """Run the discovered warrior against a standard opponent in a fresh Simulation."""
        if self.max_eval_steps <= 0:
            return {"skipped": True}
        try:
            sim = Simulation(width=12, height=12, seed=warrior.genome.seed)
            sim.add_warrior(warrior)
            opponent = sim.create_enemy("PROBE", warrior.genome.seed + 777, "berserker")
            sim.add_enemy(opponent)
            steps = 0
            while steps < self.max_eval_steps:
                if not warrior.is_alive or not opponent.is_alive:
                    break
                sim.run_step()
                steps += 1
            stats = warrior.statistics
            won = opponent.is_alive is False and warrior.is_alive
            return {
                "steps": steps,
                "survived": bool(warrior.is_alive),
                "won": bool(won),
                "damage_dealt": round(float(stats.get("damage_dealt", 0.0)), 1),
                "damage_received": round(float(stats.get("damage_received", 0.0)), 1),
                "opponent_alive": bool(opponent.is_alive),
            }
        except Exception as exc:
            return {"error": str(exc)}

    # -- persistence (isolated storage only) --------------------------------
    def save(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": "Genome Discovery",
            "isolation": _ISOLATION_MARKER,
            "seed": self.seed,
            "counter": self._counter,
            "discovered": [d.to_dict() for d in self.discovered],
        }
        self.storage_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                     encoding="utf-8")

    def load(self) -> None:
        if not self.storage_path.exists():
            return
        try:
            payload = json.loads(self.storage_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        self.discovered = [DiscoveredGenome.from_dict(d) for d in payload.get("discovered", [])]
        self._counter = int(payload.get("counter", len(self.discovered)))

    def get(self, genome_id: str) -> Optional[DiscoveredGenome]:
        for record in self.discovered:
            if record.genome_id == genome_id:
                return record
        return None

    def list_summaries(self) -> List[Dict[str, Any]]:
        return [d.summary() for d in self.discovered]