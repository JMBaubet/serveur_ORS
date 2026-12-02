"""Tests de régression des fonctions Bash d'état du script aux."""
import os
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "hermes-prepare-aux.sh"


def _state_functions() -> str:
    text = SCRIPT.read_text()
    start = text.index("state_write() {")
    end = text.index("trap on_error ERR")
    return text[start:end]


def _pbf_normalization_block() -> str:
    text = SCRIPT.read_text()
    start = text.index('BACKUP_TO_CLEAN=""')
    end = text.index("# --- Communes ---")
    return text[start:end]


def test_state_write_accepts_pending_marker_without_started_at(tmp_path):
    state_dir = tmp_path / ".state"
    state_dir.mkdir()
    (state_dir / "tunnels.json").write_text('{"state":"pending"}\n')

    command = f"""
set -euo pipefail
STATE_DIR={state_dir}
RUN_ID=test-run
CURRENT_ARTIFACT=""
{_state_functions()}
CURRENT_ARTIFACT=tunnels
state_write tunnels building
state_write tunnels failed
cat "$STATE_DIR/tunnels.json"
"""
    result = subprocess.run(
        ["bash", "-c", command],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert '"state":"failed"' in result.stdout
    assert '"startedAt"' in result.stdout


def test_communes_pipeline_uses_full_region_builder():
    text = SCRIPT.read_text()
    section = text[
        text.index("# --- Communes ---"):
        text.index("# --- Tunnels ---")
    ]

    assert "-m app.communes_extract" in section
    assert 'tags-filter "$PBF"' not in section


def test_pbf_multi_versions_desordonne_est_trie_puis_dedoublonne(
    tmp_path,
):
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    pbf = dataset / "merged.osm.pbf"
    pbf.write_text("dirty", encoding="utf-8")
    state_dir = tmp_path / "state"
    bin_dir = tmp_path / "bin"
    state_dir.mkdir()
    bin_dir.mkdir()
    command_log = tmp_path / "osmium.log"

    fake_osmium = bin_dir / "osmium"
    fake_osmium.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
printf '%s\\n' "$*" >>"$FAKE_OSMIUM_LOG"
case "$1" in
  fileinfo)
    path="${@: -1}"
    if [[ "$(cat "$path")" == "dirty" ]]; then
      printf '    Last: 2026-11-30T12:00:00Z\\n'
      printf '  Objects ordered (by type and id): no\\n'
      printf '  Multiple versions of same object: yes\\n'
    else
      printf '  Objects ordered (by type and id): yes\\n'
      printf '  Multiple versions of same object: no\\n'
    fi
    ;;
  sort)
    printf 'sorted' >"$4"
    ;;
  time-filter)
    printf 'clean' >"$4"
    ;;
  *)
    exit 2
    ;;
esac
""",
        encoding="utf-8",
    )
    fake_osmium.chmod(0o755)

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["FAKE_OSMIUM_LOG"] = str(command_log)
    command = f"""
set -euo pipefail
DATASET={dataset}
PBF={pbf}
STATE_DIR={state_dir}
BACKUP_TO_CLEAN=""
CURRENT_ARTIFACT="pbf"
log() {{ printf '[aux] %s\\n' "$*"; }}
state_write() {{ :; }}
state_is_ready() {{ return 1; }}
{_pbf_normalization_block()}
"""
    result = subprocess.run(
        ["bash", "-c", command],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert pbf.read_text() == "clean"
    assert Path(f"{pbf}.orig").read_text() == "dirty"
    operations = [
        line.split()[0]
        for line in command_log.read_text().splitlines()
        if not line.startswith("fileinfo")
    ]
    assert operations == ["sort", "time-filter"]
