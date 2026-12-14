"""Genome Discovery (isolated AI research mode) tests.

Covers: the isolated sandbox (own storage, never touches world.json), the LLM
primary path with NO silent deterministic fallback (LLMUnavailable), the
explicit deterministic option, the stub-LLM farm path, persistence round-trip,
the four API routes (status/results/farm/import-to-ludus), the single gated
bridge into the Ludus with provenance, and wiki discoverability (research mode
documented but NOT part of the live ΔCaptN command registry).
"""
import json
from pathlib import Path

import pytest

from AI_RESEARCH import (
    GenomeDiscoverySandbox, LLMClient, LLMError, LLMUnavailable,
)


def _sandbox(tmp_path, llm=None, **kwargs):
    return GenomeDiscoverySandbox(
        storage_path=str(tmp_path / "genome_discovery" / "discovered_genomes.json"),
        llm=llm, max_eval_steps=10, **kwargs)


def _reset_app(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    import main as app_module
    monkeypatch.setattr(app_module, "DATA_FILE", tmp_path / "world.json")
    monkeypatch.setenv("WARRIOR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GENOME_DISCOVERY_LLM_PROVIDER", "none")
    monkeypatch.setattr(app_module, "_genome_discovery_sandbox_instance", None)
    app_module.sim = None
    app_module.training_pool = []
    app_module.ludus = app_module.Ludus(initial_slots=5)
    app_module.vault = app_module.SharedVault()
    app_module.deleted_log = []
    return app_module, app_module.app.test_client()


# ---------------------------------------------------------------- LLM primary path
def test_llm_unavailable_when_not_configured(tmp_path):
    """No silent fallback: an unconfigured LLM raises, nothing is farmed."""
    sandbox = _sandbox(tmp_path, llm=LLMClient(provider="none"))
    with pytest.raises(LLMUnavailable):
        sandbox.discover(count=1, deterministic=False)
    assert sandbox.discovered == []


def test_deterministic_is_an_explicit_option(tmp_path):
    """deterministic=True is opt-in and produces valid, isolated genomes."""
    sandbox = _sandbox(tmp_path, llm=LLMClient(provider="none"))
    results = sandbox.discover(count=2, deterministic=True)
    assert len(results) == 2
    for record in results:
        assert record.source == "deterministic"
        assert record.genome_valid
        assert record.program_valid
        assert record.isolation == "genome_discovery"


def test_llm_path_farms_genomes(tmp_path):
    """A configured LLM whose reply parses produces source='llm' genomes."""
    class StubLLM(LLMClient):
        def __init__(self):
            super().__init__(provider="lmstudio")

        def chat(self, messages, temperature=0.7):
            return json.dumps({
                "name": "stub_tank",
                "archetype": "guardian",
                "traits": {"robustness": 80, "defense": 70, "analysis": 60},
            })

    sandbox = _sandbox(tmp_path, llm=StubLLM())
    record = sandbox.discover(count=1, deterministic=False)[0]
    assert record.source == "llm"
    assert record.genome_valid and record.program_valid
    # Program defaulted from the archetype when the LLM omitted it.
    assert record.behavior_program.strip().startswith("START:")


def test_llm_garbage_response_raises_unavailable(tmp_path):
    class GarbageLLM(LLMClient):
        def __init__(self):
            super().__init__(provider="lmstudio")

        def chat(self, messages, temperature=0.7):
            return "Sorry, I cannot help with that."

    sandbox = _sandbox(tmp_path, llm=GarbageLLM())
    with pytest.raises(LLMUnavailable, match="no usable genome proposal"):
        sandbox.discover(count=1, deterministic=False)


def test_llm_network_error_raises_unavailable(tmp_path):
    class OfflineLLM(LLMClient):
        def __init__(self):
            super().__init__(provider="lmstudio")

        def chat(self, messages, temperature=0.7):
            raise LLMError("connection refused")

    sandbox = _sandbox(tmp_path, llm=OfflineLLM())
    with pytest.raises(LLMUnavailable, match="offline/unreachable"):
        sandbox.discover(count=1, deterministic=False)


# ---------------------------------------------------------------- isolation + persistence
def test_storage_is_isolated_from_world_state(tmp_path):
    """Farming writes only its own storage file; world.json is never created."""
    sandbox = _sandbox(tmp_path, llm=LLMClient(provider="none"))
    sandbox.discover(count=1, deterministic=True)
    storage = tmp_path / "genome_discovery" / "discovered_genomes.json"
    assert storage.exists()
    assert not (tmp_path / "world.json").exists()


def test_persistence_roundtrip(tmp_path):
    sandbox = _sandbox(tmp_path, llm=LLMClient(provider="none"))
    farmed = sandbox.discover(count=2, deterministic=True)
    fresh = _sandbox(tmp_path, llm=LLMClient(provider="none"))
    assert [r.genome_id for r in fresh.discovered] == [r.genome_id for r in farmed]
    assert fresh.get(farmed[0].genome_id) is not None


def test_status_reports_isolation_and_deterministic_option(tmp_path):
    sandbox = _sandbox(tmp_path, llm=LLMClient(provider="none"))
    status = sandbox.status()
    assert status["mode"] == "Genome Discovery"
    assert status["isolation"] == "genome_discovery"
    assert status["deterministic_option"] is True
    assert status["llm_configured"] is False


# ---------------------------------------------------------------- API routes
def test_api_status(tmp_path, monkeypatch):
    _app_module, client = _reset_app(tmp_path, monkeypatch)
    resp = client.get("/api/genome-discovery/status")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["mode"] == "Genome Discovery"
    assert data["deterministic_option"] is True


def test_api_farm_deterministic_and_results(tmp_path, monkeypatch):
    _app_module, client = _reset_app(tmp_path, monkeypatch)
    resp = client.post("/api/genome-discovery/farm",
                       json={"count": 2, "deterministic": True})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "farmed" and data["count"] == 2
    # Farming alone never touches the live world.
    assert not (tmp_path / "world.json").exists()
    results = client.get("/api/genome-discovery/results").get_json()
    assert results["count"] == 2
    assert all(g["genome_valid"] for g in results["genomes"])


def test_api_farm_llm_offline_is_honest_503(tmp_path, monkeypatch):
    _app_module, client = _reset_app(tmp_path, monkeypatch)
    resp = client.post("/api/genome-discovery/farm", json={"count": 1})
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["llm_offline"] is True
    assert "deterministic option" in data["error"]


def test_api_farm_bad_count_400(tmp_path, monkeypatch):
    _app_module, client = _reset_app(tmp_path, monkeypatch)
    resp = client.post("/api/genome-discovery/farm",
                       json={"count": "many", "deterministic": True})
    assert resp.status_code == 400


def test_api_import_to_ludus_is_the_gated_bridge(tmp_path, monkeypatch):
    _app_module, client = _reset_app(tmp_path, monkeypatch)
    farmed = client.post("/api/genome-discovery/farm",
                         json={"count": 1, "deterministic": True}).get_json()
    genome_id = farmed["genomes"][0]["genome_id"]
    resp = client.post("/api/genome-discovery/import-to-ludus",
                       json={"genome_id": genome_id})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "imported_to_ludus"
    assert data["provenance"]["origin"] == "genome_discovery"
    assert data["provenance"]["genome_discovery_id"] == genome_id
    # The imported warrior is now in the live Ludus and the world persisted.
    ids = [w["id"] for w in _app_module.ludus.list_warriors()]
    assert data["warrior_id"] in ids
    assert (tmp_path / "world.json").exists()


def test_api_import_unknown_genome_404(tmp_path, monkeypatch):
    _app_module, client = _reset_app(tmp_path, monkeypatch)
    resp = client.post("/api/genome-discovery/import-to-ludus",
                       json={"genome_id": "GD-999-9999"})
    assert resp.status_code == 404


# ---------------------------------------------------------------- wiki discoverability
def test_wiki_discoverability_but_not_live_commands():
    from INTERPRETER.command_reference import COMMANDS, discover_research_modes
    modes = discover_research_modes()
    assert modes["genome_discovery"]["name"] == "Genome Discovery"
    assert modes["genome_discovery"]["deterministic_option"] is True
    # Isolation: documented in the wiki, NOT a live ΔCaptN command.
    assert "genome_discovery" not in COMMANDS
    assert "GENOME_DISCOVERY" not in COMMANDS


def test_ui_tab_is_named_genome_discovery():
    template = Path(__file__).resolve().parent.parent / "UI" / "templates" / "index.html"
    html = template.read_text(encoding="utf-8")
    assert "Genome Discovery" in html
    assert "genome-discovery-tab" in html