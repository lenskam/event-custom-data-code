"""
Version info for the event-custom-data-code mediator.

Provides data for the GET /version endpoint: git SHA, build date, and a
sha256 hash of each mapping file. OpenFn jobs can use this to verify they are
talking to a compatible mediator.
"""

import hashlib
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

REPO_ROOT = Path(__file__).resolve().parent.parent
MAPPING_DIR = REPO_ROOT / "mappings"


def get_git_sha() -> str:
    """Get current git commit SHA, or 'unknown' if git is unavailable."""
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), stderr=subprocess.DEVNULL
        )
        return sha.decode().strip()
    except Exception:
        return "unknown"


def get_build_date() -> str:
    """Get current build date in ISO 8601 format (UTC)."""
    return datetime.now(timezone.utc).isoformat()


def get_mapping_hashes() -> Dict[str, str]:
    """Compute sha256 hash of each mapping CSV file (excluding .example.csv)."""
    hashes: Dict[str, str] = {}
    if not MAPPING_DIR.is_dir():
        return hashes
    for csv_file in sorted(MAPPING_DIR.glob("*.csv")):
        if csv_file.name.endswith(".example.csv"):
            continue
        hashes[csv_file.name] = hashlib.sha256(csv_file.read_bytes()).hexdigest()
    return hashes


def get_version_info() -> dict:
    """Return version info dict for the /version endpoint."""
    return {
        "git_sha": get_git_sha(),
        "build_date": get_build_date(),
        "mapping_hashes": get_mapping_hashes(),
    }
