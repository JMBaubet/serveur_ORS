"""Tests de régression des fonctions Bash d'état du script aux."""
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "hermes-prepare-aux.sh"


def _state_functions() -> str:
    text = SCRIPT.read_text()
    start = text.index("state_write() {")
    end = text.index("trap on_error ERR")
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
