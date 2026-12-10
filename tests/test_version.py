"""
Tests for core.version module - provides data for the GET /version endpoint.

The version endpoint returns the git SHA, build date, and a sha256 hash of
each mapping file so OpenFn jobs can verify they are talking to a compatible
mediator.
"""

import hashlib
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from core.version import get_build_date, get_git_sha, get_mapping_hashes, get_version_info

MAPPING_DIR = Path(__file__).resolve().parent.parent / "mappings"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestGetGitSha:
    def test_returns_git_sha_from_subprocess(self):
        fake_sha = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"
        with patch("core.version.subprocess.check_output", return_value=fake_sha.encode()):
            assert get_git_sha() == fake_sha

    def test_returns_unknown_when_git_fails(self):
        with patch(
            "core.version.subprocess.check_output",
            side_effect=subprocess.CalledProcessError(1, "git rev-parse"),
        ):
            assert get_git_sha() == "unknown"

    def test_strips_whitespace_from_git_output(self):
        with patch(
            "core.version.subprocess.check_output",
            return_value=b"a1b2c3d4e5f6\n",
        ):
            assert get_git_sha() == "a1b2c3d4e5f6"


class TestGetBuildDate:
    def test_returns_iso_format_timestamp(self):
        date_str = get_build_date()
        # Must be parseable as ISO 8601
        from datetime import datetime

        datetime.fromisoformat(date_str)

    def test_returns_string(self):
        assert isinstance(get_build_date(), str)
        assert len(get_build_date()) > 0


class TestGetMappingHashes:
    def test_returns_hash_for_each_mapping_file(self):
        hashes = get_mapping_hashes()
        assert isinstance(hashes, dict)

        # Every expected mapping file should have an entry
        for csv_file in sorted(MAPPING_DIR.glob("*.csv")):
            if csv_file.name.endswith(".example.csv"):
                continue
            key = csv_file.name
            assert key in hashes, f"Missing hash for {key}"
            assert hashes[key] == _sha256_file(csv_file)

    def test_returns_empty_dict_when_no_mapping_dir(self):
        with patch("core.version.MAPPING_DIR", Path("/nonexistent")):
            assert get_mapping_hashes() == {}

    def test_hashes_are_64_char_hex(self):
        hashes = get_mapping_hashes()
        for key, value in hashes.items():
            assert len(value) == 64
            int(value, 16)  # raises if not valid hex


class TestGetVersionInfo:
    def test_returns_all_expected_keys(self):
        info = get_version_info()
        assert set(info.keys()) == {"git_sha", "build_date", "mapping_hashes"}

    def test_build_date_is_iso_format(self):
        info = get_version_info()
        from datetime import datetime

        datetime.fromisoformat(info["build_date"])

    def test_mapping_hashes_is_dict(self):
        info = get_version_info()
        assert isinstance(info["mapping_hashes"], dict)
