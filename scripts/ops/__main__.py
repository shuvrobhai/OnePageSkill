"""Allow running as `python -m ops` or directly via `python scripts/ops/__main__.py`."""
import sys
from pathlib import Path

try:
    from .cli import main
except (ImportError, ValueError):
    # Enable running directly: python3 scripts/ops/__main__.py
    parent_dir = str(Path(__file__).resolve().parent.parent)
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    from ops.cli import main

if __name__ == "__main__":
    main()