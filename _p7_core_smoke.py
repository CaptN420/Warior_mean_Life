
import sys
sys.path.insert(0, ".")
from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.memory.memory import WarriorMemory
from CORE.identity.warrior_identity import create_warrior_id
from CORE.warrior import Warrior

def make_warrior(name="TEST", seed=7):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())

w = make_warrior()
assert w.permanent_knowledge == {} and w.genome.genetic_knowledge == []

# Add genetic knowledge, then re-seal the checksum (what STORE GENE will do).
w.permanent_knowledge["enemy_profile"] = {"subject": "enemy", "value": {"weakness": "fire"}, "layer": "PERMANENT"}
w.genome.genetic_knowledge.append({"subject": "enemy", "value": "fire", "validation": "validated"})
w.genome.record_evolution("genetic_knowledge_added", {"count": 1})  # re-seals checksum

d = w.to_dict()
assert "permanent_knowledge" in d and "genetic_knowledge" in d["genome"]
w2 = Warrior.from_dict(d)
assert w2.permanent_knowledge["enemy_profile"]["value"]["weakness"] == "fire"
assert w2.genome.genetic_knowledge[0]["validation"] == "validated"
assert w2.genome.validate(), "genome checksum must validate after round-trip"

# Legacy save (no genetic_knowledge key) loads and re-seals cleanly.
legacy = w.to_dict()
del legacy["genome"]["genetic_knowledge"]
legacy["genome"]["checksum"] = "stale"
w3 = Warrior.from_dict(legacy)
assert w3.genome.genetic_knowledge == []
assert w3.genome.validate(), "legacy genome must re-seal and validate"

# Mutation carries genetic_knowledge forward.
m = w.genome.mutate(0.1)
assert len(m.genetic_knowledge) == 1 and m.genetic_knowledge[0]["validation"] == "validated"

print("CORE SMOKE OK: round-trip, legacy re-seal, mutation inheritance all pass")
