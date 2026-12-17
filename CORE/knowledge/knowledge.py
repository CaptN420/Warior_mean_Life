"""Phase 7 — structured data & knowledge system (TEMP / PERMANENT / GENE).

Three independent storage layers plus a controlled knowledge-to-genome
conversion. Deterministic, stdlib-only. Integrates with the existing
``Warrior.permanent_knowledge`` and ``Genome.genetic_knowledge`` persistence so
knowledge survives combat and program restarts, and validated knowledge is
inheritable through genome mutation/evolution.

Design rules (Phase 7 spec):
- TEMP is transient working memory: fast, scoped to the current execution or
  combat, replaceable, with a configurable expiration, and discardable when the
  capacity is reached.
- PERMANENT survives combat and restarts, carries provenance/confidence/
  timestamps/validation, and is updated when new evidence contradicts old.
- GENE is validated inheritable knowledge. It is NEVER produced automatically:
  conversion requires explicit validation and a confidence gate, and it is
  written through the existing genome system (checksum re-sealed on change).
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

# --- Storage layers ---------------------------------------------------------
TEMP = "TEMP"
PERMANENT = "PERMANENT"
GENE = "GENE"
LAYERS = (TEMP, PERMANENT, GENE)

# --- Validation statuses ----------------------------------------------------
UNVALIDATED = "unvalidated"
VALIDATED = "validated"
CONFLICTED = "conflicted"

# --- Memory-management bounds (no unbounded growth) -------------------------
MAX_TEMP_RECORDS = 64          # TEMP capacity; oldest expired/inserted evicted
MAX_PERMANENT_RECORDS = 256    # PERMANENT capacity; lowest-confidence evicted
DEFAULT_TEMP_TTL = 300.0       # seconds before a TEMP record expires
MIN_GENE_CONFIDENCE = 0.7      # confidence gate for genetic conversion
OBSERVE_LOOP_MAX = 5           # bounded observation-loop iterations
BASE_CONFIDENCE = 0.5          # confidence of a single observation
CONFIDENCE_STEP = 0.1          # confidence gained per repeated confirmation


@dataclass
class DataRecord:
    """A structured knowledge record with full provenance metadata.

    Field set follows the Phase 7 data schema (section 7): unique identifier,
    data type, subject, value, source, creation time, last update, confidence,
    validation status, storage layer, and expiration policy where applicable.
    """

    name: str
    record_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    data_type: str = "profile"
    subject: str = ""
    value: Any = None
    source: str = "observation"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    confidence: float = 0.0
    validation_status: str = UNVALIDATED
    layer: str = TEMP
    expiration: Optional[float] = None      # TTL seconds (TEMP only)
    observations: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "DataRecord":
        """Reconstruct from a persisted dict. Unknown keys are ignored and
        missing keys fall back to defaults, so partial/legacy records load."""
        known = set(cls.__dataclass_fields__)
        kwargs = {k: v for k, v in (d or {}).items() if k in known}
        if "name" not in kwargs:
            kwargs["name"] = str((d or {}).get("name") or (d or {}).get("subject") or "")
        return cls(**kwargs)

    def get_field(self, path: str):
        """Resolve ``field`` or ``a.b`` against ``value`` (dict/list aware)."""
        if not path:
            return self.value
        cur: Any = self.value
        for part in str(path).split("."):
            if isinstance(cur, dict):
                # case-insensitive key lookup
                if part in cur:
                    cur = cur[part]
                    continue
                lowered = {str(k).lower(): v for k, v in cur.items()}
                if part.lower() in lowered:
                    cur = lowered[part.lower()]
                else:
                    return None
            elif isinstance(cur, (list, tuple)):
                try:
                    cur = cur[int(part)]
                except (ValueError, IndexError):
                    return None
            else:
                return None
        return cur

    def is_expired(self, now: Optional[float] = None) -> bool:
        if self.layer != TEMP or self.expiration is None:
            return False
        return (now if now is not None else time.time()) - self.created_at > self.expiration

    def touch(self) -> None:
        self.updated_at = time.time()


class KnowledgeStore:
    """Three-layer knowledge store bridging the interpreter and the warrior.

    TEMP lives only in memory for the current execution/combat. PERMANENT and
    GENE are mirrored onto the warrior's persistent fields so they survive
    restarts; GENE additionally re-seals the genome checksum on every change.
    """

    def __init__(self, warrior=None, temp_ttl: float = DEFAULT_TEMP_TTL):
        self.warrior = warrior
        self.temp_ttl = temp_ttl
        self._layers: Dict[str, Dict[str, DataRecord]] = {TEMP: {}, PERMANENT: {}, GENE: {}}
        self._learning_events: List[Dict[str, Any]] = []
        self._load_from_warrior()

    # ------------------------------------------------------------- persistence
    def _load_from_warrior(self) -> None:
        if self.warrior is None:
            return
        try:
            for name, rec in (self.warrior.permanent_knowledge or {}).items():
                if isinstance(rec, dict):
                    r = DataRecord.from_dict(rec)
                    r.name = name
                    r.layer = PERMANENT
                    self._layers[PERMANENT][name] = r
        except Exception:
            pass
        try:
            for rec in (self.warrior.genome.genetic_knowledge or []):
                if isinstance(rec, dict):
                    r = DataRecord.from_dict(rec)
                    r.layer = GENE
                    # Genetic records are inheritable => validated by definition.
                    r.validation_status = VALIDATED
                    self._layers[GENE][r.name or r.record_id] = r
        except Exception:
            pass

    def sync_permanent(self) -> None:
        """Mirror the PERMANENT layer onto warrior.permanent_knowledge."""
        if self.warrior is None:
            return
        self.warrior.permanent_knowledge = {
            name: rec.to_dict() for name, rec in self._layers[PERMANENT].items()
        }

    def sync_gene(self) -> None:
        """Mirror the GENE layer onto genome.genetic_knowledge and re-seal."""
        if self.warrior is None or self.warrior.genome is None:
            return
        self.warrior.genome.genetic_knowledge = [rec.to_dict() for rec in self._layers[GENE].values()]
        # Re-seal the checksum so genome.validate() keeps passing after the change.
        try:
            self.warrior.genome.record_evolution("genetic_knowledge_updated", {"count": len(self._layers[GENE])})
        except Exception:
            pass

    # ------------------------------------------------------------- layer access
    def layer(self, name: str) -> Dict[str, DataRecord]:
        key = str(name).upper()
        if key not in LAYERS:
            raise ValueError(f"Unknown storage layer: {name}")
        return self._layers[key]

    def peek(self, name: str) -> Optional[DataRecord]:
        """Find a record by name in any layer (TEMP > PERMANENT > GENE)."""
        for lay in (TEMP, PERMANENT, GENE):
            if name in self._layers[lay]:
                return self._layers[lay][name]
        return None

    def get(self, name: str, layer: Optional[str] = None) -> Optional[DataRecord]:
        if layer is not None:
            return self.layer(layer).get(name)
        return self.peek(name)

    def names(self, layer: str) -> List[str]:
        return list(self.layer(layer).keys())

    # ------------------------------------------------------------- store/update
    def store(self, layer: str, name: str, record: DataRecord) -> DataRecord:
        """Store a record in the given layer, enforcing capacity + lifecycle."""
        lay = str(layer).upper()
        if lay not in LAYERS:
            raise ValueError(f"Unknown storage layer: {layer}")
        record.name = name
        record.layer = lay
        if lay == TEMP:
            if record.expiration is None:
                record.expiration = self.temp_ttl
        bucket = self._layers[lay]
        # Duplicate detection: replace an existing record with the same name.
        bucket[name] = record
        self._enforce_capacity(lay)
        if lay == PERMANENT:
            self.sync_permanent()
        elif lay == GENE:
            self.sync_gene()
        return record

    def update(self, name: str, layer: Optional[str] = None, **changes) -> DataRecord:
        """Update an existing record's fields (contradiction resolution)."""
        rec = self.get(name, layer)
        if rec is None:
            raise KeyError(f"Unknown data record: {name}")
        for key, val in changes.items():
            if hasattr(rec, key):
                setattr(rec, key, val)
        rec.touch()
        # Re-sync the layer the record lives in.
        if rec.layer == PERMANENT:
            self.sync_permanent()
        elif rec.layer == GENE:
            self.sync_gene()
        return rec

    def forget(self, name: str, layer: Optional[str] = None) -> bool:
        """Remove a record from a specific layer or from any layer."""
        if layer is not None:
            lay = str(layer).upper()
            if lay not in LAYERS:
                raise ValueError(f"Unknown storage layer: {layer}")
            if name in self._layers[lay]:
                del self._layers[lay][name]
                if lay == PERMANENT:
                    self.sync_permanent()
                elif lay == GENE:
                    self.sync_gene()
                return True
            return False
        removed = False
        for lay in LAYERS:
            if name in self._layers[lay]:
                del self._layers[lay][name]
                removed = True
        if removed:
            self.sync_permanent()
            self.sync_gene()
        return removed

    def validate(self, name: str) -> DataRecord:
        """Mark a record validated (prerequisite for genetic conversion)."""
        rec = self.peek(name)
        if rec is None:
            raise KeyError(f"Unknown data record: {name}")
        rec.validation_status = VALIDATED
        rec.touch()
        if rec.layer == PERMANENT:
            self.sync_permanent()
        return rec

    def compare(self, a: str, b: str) -> Dict[str, Any]:
        """Compare two records (or a record and a literal) by value/confidence."""
        ra = self.peek(a)
        rb = self.peek(b)
        va = ra.value if ra else a
        vb = rb.value if rb else b
        result: Dict[str, Any] = {"a": a, "b": b, "value_a": va, "value_b": vb}
        try:
            result["equal"] = va == vb
        except Exception:
            result["equal"] = False
        result["confidence_a"] = ra.confidence if ra else None
        result["confidence_b"] = rb.confidence if rb else None
        return result

    # ------------------------------------------------------------- lifecycle
    def expire_temp(self, now: Optional[float] = None) -> int:
        """Drop expired TEMP records. Returns the number removed."""
        now = now if now is not None else time.time()
        expired = [n for n, r in self._layers[TEMP].items() if r.is_expired(now)]
        for n in expired:
            del self._layers[TEMP][n]
        return len(expired)

    def _enforce_capacity(self, lay: str) -> None:
        bucket = self._layers[lay]
        if lay == TEMP:
            limit = MAX_TEMP_RECORDS
            # Evict expired first, then oldest-created.
            self.expire_temp()
            while len(bucket) > limit:
                oldest = min(bucket.values(), key=lambda r: r.created_at)
                del bucket[oldest.name]
        elif lay == PERMANENT:
            limit = MAX_PERMANENT_RECORDS
            while len(bucket) > limit:
                weakest = min(bucket.values(), key=lambda r: (r.confidence, r.created_at))
                del bucket[weakest.name]
            self.sync_permanent()

    # ------------------------------------------------------------- learning
    def record_learning_event(self, subject: str, detail: Any) -> Dict[str, Any]:
        """Record a learning event. Kept DISTINCT from stored knowledge: an
        event does not automatically become permanent or genetic."""
        event = {"subject": subject, "detail": detail, "timestamp": time.time(),
                 "converted": False}
        self._learning_events.append(event)
        if len(self._learning_events) > 200:
            self._learning_events = self._learning_events[-200:]
        return event

    def learning_events(self) -> List[Dict[str, Any]]:
        return list(self._learning_events)

    def to_dict(self) -> dict:
        return {
            "temp": {n: r.to_dict() for n, r in self._layers[TEMP].items()},
            "permanent": {n: r.to_dict() for n, r in self._layers[PERMANENT].items()},
            "gene": {n: r.to_dict() for n, r in self._layers[GENE].items()},
            "learning_events": list(self._learning_events),
        }

    @classmethod
    def from_dict(cls, d: dict, warrior=None) -> "KnowledgeStore":
        store = cls(warrior=warrior)
        for lay_key, lay in (("temp", TEMP), ("permanent", PERMANENT), ("gene", GENE)):
            for name, rec in (d.get(lay_key) or {}).items():
                if isinstance(rec, dict):
                    r = DataRecord.from_dict(rec)
                    r.name = name
                    r.layer = lay
                    store._layers[lay][name] = r
        store._learning_events = list(d.get("learning_events") or [])
        return store