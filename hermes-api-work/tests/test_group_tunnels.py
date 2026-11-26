import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "group_tunnels.py"
PREPARE_SCRIPT = ROOT / "scripts" / "hermes-prepare-aux.sh"


def _load_group_tunnels():
    spec = importlib.util.spec_from_file_location("group_tunnels", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_group_tunnels_keeps_only_roads_with_tunnel_tag(tmp_path):
    module = _load_group_tunnels()
    opl = tmp_path / "tunnels.opl"
    output = tmp_path / "tunnels.json"
    opl.write_text(
        "\n".join([
            "w1 v1 dV c0 t i0 Ttunnel=avalanche_protector,highway=secondary Nn1,n2",
            "w2 v1 dV c0 t i0 Ttunnel=yes,highway=primary Nn3,n4",
            "w3 v1 dV c0 t i0 Ttunnel=yes,railway=rail Nn5,n6",
            "w4 v1 dV c0 t i0 Ttunnel=no,highway=secondary Nn7,n8",
            "w5 v1 dV c0 t i0 Thighway=secondary Nn9,n10",
            "w6 v1 dV c0 t i0 Ttunnel=,highway=secondary Nn11,n12",
        ]),
        encoding="utf-8",
    )

    module.group_tunnels(opl, output)
    groups = json.loads(output.read_text(encoding="utf-8"))

    way_ids = {
        way_id
        for group in groups
        for way_id in group["wayIds"]
    }
    assert way_ids == {"1", "2"}


def test_prepare_script_does_not_restrict_tunnel_values():
    script = PREPARE_SCRIPT.read_text(encoding="utf-8")
    assert "w/tunnel=yes,highway" not in script
    assert '"$PBF" w/tunnel -f opl' in script


@pytest.mark.skipif(shutil.which("osmium") is None, reason="osmium absent")
def test_osmium_key_filter_keeps_avalanche_protector(tmp_path):
    source = tmp_path / "test.osm"
    output = tmp_path / "test.opl"
    source.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <node id="1" lat="43.730" lon="7.420"/>
  <node id="2" lat="43.740" lon="7.420"/>
  <way id="100">
    <nd ref="1"/>
    <nd ref="2"/>
    <tag k="tunnel" v="avalanche_protector"/>
    <tag k="highway" v="secondary"/>
  </way>
</osm>
""",
        encoding="utf-8",
    )

    subprocess.run(
        [
            "osmium", "tags-filter", str(source), "w/tunnel",
            "-f", "opl", "-o", str(output), "--overwrite",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    opl = output.read_text(encoding="utf-8")
    assert "w100 " in opl
    assert "tunnel=avalanche_protector" in opl
