"""Offline smoke audit for Warrior Road Life core workflows."""
from __future__ import annotations
import argparse
import tempfile
from pathlib import Path

from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.warrior import Warrior
from CORE.transfer.warrior_package import WarriorPackageManager
from CORE.ludus import Ludus
from EVOLUTION.genetics import breed
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from TRAINING.factory import WarriorGenerationFactory
from WORLD.expedition import ExpeditionManager
from simulate import Simulation


def make_warrior(name: str, seed: int) -> Warrior:
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    return Warrior(create_warrior_id(name, seed), Genome(traits, seed, 0, []), WarriorMemory())


def run_audit(include_api: bool = False) -> bool:
    checks = []
    def check(name, fn):
        try:
            fn(); checks.append((name, True, "OK"))
        except Exception as exc:
            checks.append((name, False, str(exc)))

    def genome_check():
        a = make_warrior("AUDIT_A", 101)
        assert a.genome.validate()
        assert Genome.from_dict(a.genome.to_dict()).validate()
        assert a.genome.mutate(.2).validate()
    check("Genome integrity / mutation", genome_check)

    def language_check():
        w = make_warrior("LANG", 102)
        code = 'START:\nSET count = 1\nIF count == 1 THEN\n RUN ATTACK\nELSE\n RUN RETREAT\nEND'
        engine = ΔCaptNInterpreter(w)
        result = engine.execute(code, {"enemy_distance": 1})
        assert result.success and engine.context.variables["ACTION"] == "attack", result.error
    check("ΔCaptN execution", language_check)

    def simulation_check():
        sim = Simulation(seed=103)
        sim.add_warrior(sim.create_warrior("AUDIT_PLAYER", 103, "tactician"))
        sim.add_enemy(sim.create_enemy("AUDIT_OPPONENT", 104, "guardian"))
        sim.run(5)
        assert sim.step == 5 and sim.decisions_log
    check("Shared-brain arena simulation", simulation_check)

    def factory_check():
        pop = WarriorGenerationFactory(105).generate(16)
        assert len(pop) == 16 and len({w.id for w in pop}) == 16
        assert all(w.genome.validate() and w.behavior_program for w in pop)
    check("Population generation", factory_check)

    def transfer_check():
        a = make_warrior("EXPORT", 106)
        b = WarriorPackageManager.import_bytes(WarriorPackageManager.export_bytes(a))
        assert b.id != a.id and b.provenance["imported_from"] == a.id
    check("Warrior package import/export", transfer_check)

    def ludus_breeding_check():
        a, b = make_warrior("PARENT_A", 107), make_warrior("PARENT_B", 108)
        child = breed(a, b, "AUDIT_CHILD", 109)
        assert child.genome.lineage == [a.id, b.id]
        ludus = Ludus(1); ludus.add(a); ludus.expand(1); ludus.add(child)
        assert len(ludus.list_warriors()) == 2
    check("Ludus and genetic inheritance", ludus_breeding_check)

    def expedition_check():
        team = [make_warrior(f"EXP_{i}", 110 + i) for i in range(3)]
        result = ExpeditionManager(111).launch(team, "ancient_ruins", 3)
        assert result["steps"] <= 3 and all(w.statistics.get("expeditions") for w in team)
    check("3–5 Warrior expedition", expedition_check)

    if include_api:
        def api_check():
            from main import app
            client = app.test_client()
            assert client.get("/api/status").status_code == 200
            assert client.get("/api/commands").status_code == 200
            assert client.post("/api/run").status_code == 200
        check("Flask API smoke test", api_check)

    print("=" * 64)
    print("WARRIOR ROAD LIFE — SYSTEM AUDIT")
    print("=" * 64)
    for name, passed, detail in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {name}: {detail}")
    passed = sum(ok for _, ok, _ in checks)
    print(f"\nResult: {passed}/{len(checks)} checks passed")
    return passed == len(checks)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", action="store_true", help="also test Flask API endpoints")
    args = parser.parse_args()
    raise SystemExit(0 if run_audit(args.api) else 1)
