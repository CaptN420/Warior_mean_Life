"""Écriture des deltas + snapshots — livrable 4.

Journal : une ligne JSON par action (format imposé par la spec), Y COMPRIS
les actions sans effet (no_effect). Snapshots : état complet + état du rng,
tous les `snapshot_interval` ticks et à chaque mort.

Déterminisme : aucun horodatage murale nulle part ; sérialisation
`sort_keys` + compacte -> fichiers octet-pour-octet reproductibles à
graine égale. Aucun effet de bord hors de ces deux fichiers.
"""

import json
import os


def _ensure_parent(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)


def _dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


class JournalWriter:
    """Journal append-only : une ligne JSON par action."""

    def __init__(self, path: str):
        self.path = path
        _ensure_parent(path)
        self._fh = open(path, "a", encoding="utf-8")

    def write(self, line: dict) -> None:
        self._fh.write(_dump(line) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    @staticmethod
    def read(path: str) -> list:
        with open(path, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]


class SnapshotStore:
    """Snapshots append-only (JSONL) : état complet du monde + état du rng.

    Un snapshot permet la reconstruction temps réel : world + rng_state
    suffisent à rejouer les deltas et retrouver le résultat final identique.
    """

    def __init__(self, path: str):
        self.path = path
        _ensure_parent(path)
        self._fh = open(path, "a", encoding="utf-8")
        self.count = 0  # nombre de snapshots écrits (sert à numéroler snap_XXXX)

    def save(self, snapshot: dict) -> None:
        self._fh.write(_dump(snapshot) + "\n")
        self._fh.flush()
        self.count += 1

    def close(self) -> None:
        self._fh.close()

    @staticmethod
    def read(path: str) -> list:
        with open(path, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]
