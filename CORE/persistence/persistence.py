"""
WarriorPersistence: Save/load warrior state to/from disk.

Supports:
    - JSON format (human-readable, portable)
    - Backup with timestamp
    - Version tracking for migration
    - Atomic writes (write to temp, then rename)
"""
import json
import os
import time
import shutil
import re
import tempfile
from pathlib import Path
from typing import Optional, Any
from enum import Enum


class PersistenceFormat(Enum):
    """Supported persistence formats."""
    JSON = "json"
    JSON_COMPRESSED = "json_gz"


class WarriorPersistence:
    """
    Handle persistence of warrior and simulation state.
    
    All paths are relative to the simulation root directory.
    Files are written atomically to prevent corruption.
    """

    def __init__(self, base_path: str):
        """
        Initialize persistence layer.
        
        Args:
            base_path: Root directory for all saved data.
        """
        self.base_path = Path(base_path)
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        """Create necessary subdirectories."""
        for subdir in ['warriors', 'genomes', 'memories', 'equipment', 'logs', 'backups']:
            (self.base_path / subdir).mkdir(parents=True, exist_ok=True)

    def save_warrior(self, warrior_data: dict, warrior_id: str) -> Path:
        """
        Save a warrior's complete state.
        
        Args:
            warrior_data: Serialized warrior state dictionary.
            warrior_id: Warrior's unique identifier.
            
        Returns:
            Path where the file was saved.
        """
        warrior_id = self._safe_id(warrior_id)
        path = self.base_path / 'warriors' / f"{warrior_id}.json"
        self._atomic_write(path, warrior_data)
        return path

    def load_warrior(self, warrior_id: str) -> Optional[dict]:
        """
        Load a warrior's state.
        
        Args:
            warrior_id: Warrior's unique identifier.
            
        Returns:
            Warrior data dictionary, or None if not found.
        """
        warrior_id = self._safe_id(warrior_id)
        path = self.base_path / 'warriors' / f"{warrior_id}.json"
        if not path.exists():
            return None
        with open(path, 'r') as f:
            return json.load(f)

    def list_warriors(self) -> list[str]:
        """List all saved warrior IDs."""
        warriors_dir = self.base_path / 'warriors'
        if not warriors_dir.exists():
            return []
        return [
            f.stem for f in warriors_dir.glob('*.json')
        ]

    def delete_warrior(self, warrior_id: str) -> bool:
        """Delete a warrior's saved state. Returns True if deleted."""
        warrior_id = self._safe_id(warrior_id)
        path = self.base_path / 'warriors' / f"{warrior_id}.json"
        if path.exists():
            path.unlink()
            return True
        return False

    def backup_warrior(self, warrior_id: str) -> Optional[Path]:
        """
        Create a timestamped backup of a warrior.
        
        Returns:
            Path to the backup file, or None if warrior not found.
        """
        warrior_id = self._safe_id(warrior_id)
        original = self.load_warrior(warrior_id)
        if original is None:
            return None
        
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        backup_path = self.base_path / 'backups' / f"{warrior_id}_{timestamp}.json"
        self._atomic_write(backup_path, original)
        return backup_path

    @staticmethod
    def _safe_id(warrior_id: str) -> str:
        value = str(warrior_id)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
            raise ValueError("Invalid Warrior ID")
        return value

    def _atomic_write(self, path: Path, data: Any) -> None:
        """Write JSON atomically without concurrent temp-file collisions."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
                f.flush(); os.fsync(f.fileno())
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name): os.unlink(tmp_name)

    def log_event(self, event_type: str, data: dict) -> None:
        """
        Log a simulation event.
        
        Events are stored in chronological log files.
        """
        log_dir = self.base_path / 'logs'
        log_dir.mkdir(parents=True, exist_ok=True)
        
        # Rotate logs daily
        today = time.strftime("%Y%m%d")
        log_path = log_dir / f"events_{today}.jsonl"
        
        log_entry = {
            "timestamp": time.time(),
            "type": event_type,
            "data": data
        }
        
        with open(log_path, 'a') as f:
            f.write(json.dumps(log_entry) + '\n')

    def read_logs(
        self,
        event_type: Optional[str] = None,
        since: Optional[float] = None,
        limit: int = 100
    ) -> list[dict]:
        """
        Read simulation logs.
        
        Args:
            event_type: Optional filter by event type.
            since: Optional minimum timestamp.
            limit: Maximum number of entries to return.
        """
        log_dir = self.base_path / 'logs'
        entries = []
        
        for log_file in sorted(log_dir.glob('*.jsonl')):
            with open(log_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    entry = json.loads(line)
                    if event_type and entry.get('type') != event_type:
                        continue
                    if since and entry.get('timestamp', 0) < since:
                        continue
                    entries.append(entry)
        
        return entries[-limit:]
