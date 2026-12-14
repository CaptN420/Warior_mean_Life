"""Compatibility entry point; the canonical Flask application lives in main.py."""
import os
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from main import app, bootstrap

if __name__ == "__main__":
    bootstrap()
    app.run(host=os.environ.get("WARRIOR_HOST", "127.0.0.1"),
            port=int(os.environ.get("WARRIOR_PORT", "5000")), debug=False)
