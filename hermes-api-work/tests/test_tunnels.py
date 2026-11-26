"""Tests unitaires pour app/tunnels.py (sans dépendance à map_matching_2)."""
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from app.tunnels import (
    TunnelIndex,
    TunnelParams,
    _run_map_matching,
    detect,
    _check_altimetric,
)


def _group(gid, name, wids):
    return {"groupId": gid, "name": name, "wayIds": [str(w) for w in wids]}


def _index(*groups):
    return TunnelIndex.from_groups(list(groups))


# --- TunnelIndex ------------------------------------------------------------

def test_index_lookup():
    idx = _index(
        _group("g-1", "Tunnel A", [100, 101, 102]),
        _group("g-2", "Tunnel B", [200]),
    )
    assert idx.count == 2
    assert idx.by_way["100"]["groupId"] == "g-1"
    assert idx.by_way["102"]["name"] == "Tunnel A"
    assert idx.by_way["200"]["groupId"] == "g-2"
    assert idx.by_way.get("999") is None


def test_index_tolerates_w_prefix():
    """Si le .json contient 'w100' (ancien format doc), on strip quand même."""
    idx = TunnelIndex.from_groups([
        {"groupId": "g-1", "name": "T", "wayIds": ["w100", "w101"]},
    ])
    assert idx.by_way["100"]["groupId"] == "g-1"
    assert idx.by_way.get("w100") is None


# --- detect (mocks map_matching_2) -----------------------------------------

def test_map_matching_accepts_is_result_numeric(monkeypatch, tmp_path):
    def fake_run(cmd, **_kwargs):
        output_dir = Path(cmd[cmd.index("--output") + 1])
        (output_dir / "matches.csv").write_text(
            "id,aborted\nt,no\n",
            encoding="utf-8",
        )
        (output_dir / "candidates.csv").write_text(
            "id,part_index,set_index,candidate_index,edge_id,projection,is_result\n"
            't,0,0,0,100,"LINESTRING(7.42 43.74,7.42 43.74)",1\n'
            't,0,1,0,200,"POINT (7.43 43.75)",true\n'
            't,0,2,0,300,"POINT (7.44 43.76)",0\n'
            't,0,3,0,400,"INVALID()",1\n',
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr("app.tunnels.subprocess.run", fake_run)
    points = [[7.42, 43.73], [7.42, 43.75]]
    found = _run_map_matching(points, tmp_path / "mm", tmp_path)

    assert [candidate["edge_id"] for candidate in found] == ["100", "200"]
    assert (found[0]["lon"], found[0]["lat"]) == (7.42, 43.74)
    assert (found[1]["lon"], found[1]["lat"]) == (7.43, 43.75)
    assert [candidate["set_index"] for candidate in found] == [0, 1]


def test_detect_simple(monkeypatch):
    # Mock _run_map_matching
    fake_cands = [
        {"edge_id": "100", "lon": 7.42, "lat": 43.74},
        {"edge_id": "101", "lon": 7.422, "lat": 43.741},
        {"edge_id": "102", "lon": 7.424, "lat": 43.742},
    ]
    monkeypatch.setattr(
        "app.tunnels._run_map_matching",
        lambda pts, net, tmp: fake_cands,
    )
    # Mock network_dir.exists
    monkeypatch.setattr(
        "app.tunnels.Path",
        lambda p: type("P", (), {"exists": lambda self: True})()
        if "mm" in str(p) else __import__("pathlib").Path(p),
    )

    idx = _index(_group("g-1", "Tunnel A", [100, 101, 102]))
    # Trace linéaire : 0 → 1 km vers le nord
    points = [
        [7.42, 43.73],
        [7.42, 43.74],
        [7.42, 43.75],
    ]
    found = detect(points, "ds-test", idx, TunnelParams(minLengthM=10))

    assert len(found) == 1
    t = found[0]
    assert t["groupId"] == "g-1"
    assert t["name"] == "Tunnel A"
    assert t["startKm"] > 0
    assert t["endKm"] > t["startKm"]
    assert t["lengthM"] > 0


def test_detect_below_min_length(monkeypatch):
    # 1 edge sur une trace très longue → lengthM faible
    fake_cands = [{"edge_id": "100", "lon": 7.42, "lat": 43.7301}]
    monkeypatch.setattr(
        "app.tunnels._run_map_matching",
        lambda pts, net, tmp: fake_cands,
    )
    monkeypatch.setattr(
        "app.tunnels.Path",
        lambda p: type("P", (), {"exists": lambda self: True})()
        if "mm" in str(p) else __import__("pathlib").Path(p),
    )
    idx = _index(_group("g-1", "Tunnel court", [100]))
    points = [[7.42, 43.0], [7.42, 44.0]]  # ~111 km
    found = detect(points, "ds-test", idx, TunnelParams(minLengthM=1000))
    assert len(found) == 0


def test_detect_unknown_edges_ignored(monkeypatch):
    # edges hors tunnels → aucun résultat
    fake_cands = [{"edge_id": "999", "lon": 7.42, "lat": 43.74}]
    monkeypatch.setattr(
        "app.tunnels._run_map_matching",
        lambda pts, net, tmp: fake_cands,
    )
    monkeypatch.setattr(
        "app.tunnels.Path",
        lambda p: type("P", (), {"exists": lambda self: True})()
        if "mm" in str(p) else __import__("pathlib").Path(p),
    )
    idx = _index(_group("g-1", "T", [100]))
    points = [[7.42, 43.73], [7.42, 43.75]]
    found = detect(points, "ds-test", idx, TunnelParams())
    assert found == []


def test_detect_same_tunnel_twice_keeps_two_occurrences(monkeypatch):
    fake_cands = [
        {"edge_id": "100", "lon": 7.42, "lat": 43.739},
        {"edge_id": "101", "lon": 7.42, "lat": 43.741},
        {"edge_id": "999", "lon": 7.42, "lat": 43.744},
        {"edge_id": "100", "lon": 7.42, "lat": 43.748},
        {"edge_id": "101", "lon": 7.42, "lat": 43.750},
    ]
    monkeypatch.setattr(
        "app.tunnels._run_map_matching",
        lambda pts, net, tmp: fake_cands,
    )
    monkeypatch.setattr(
        "app.tunnels.Path",
        lambda p: type("P", (), {"exists": lambda self: True})()
        if "mm" in str(p) else __import__("pathlib").Path(p),
    )

    idx = _index(_group("g-1", "Tunnel A", [100, 101]))
    points = [[7.42, 43.73], [7.42, 43.755]]
    found = detect(points, "ds-test", idx, TunnelParams(minLengthM=150))

    assert [t["id"] for t in found] == ["t-001", "t-002"]
    assert all(t["groupId"] == "g-1" for t in found)
    assert found[0]["endKm"] < found[1]["startKm"]
    assert all(t["lengthM"] >= 150 for t in found)


def test_detect_uses_track_indices_on_self_overlapping_trace(monkeypatch):
    fake_cands = [
        {"edge_id": "100", "lon": 7.42, "lat": 43.74, "set_index": 0},
        {"edge_id": "100", "lon": 7.42, "lat": 43.74, "set_index": 1},
        {"edge_id": "999", "lon": 7.42, "lat": 43.74, "set_index": 2},
        {"edge_id": "100", "lon": 7.42, "lat": 43.74, "set_index": 3},
        {"edge_id": "100", "lon": 7.42, "lat": 43.74, "set_index": 4},
    ]
    monkeypatch.setattr(
        "app.tunnels._run_map_matching",
        lambda pts, net, tmp: fake_cands,
    )
    monkeypatch.setattr(
        "app.tunnels.Path",
        lambda p: type("P", (), {"exists": lambda self: True})()
        if "mm" in str(p) else __import__("pathlib").Path(p),
    )

    idx = _index(_group("g-1", "Tunnel A", [100]))
    points = [
        [7.42, 43.73],
        [7.42, 43.74],
        [7.42, 43.75],
        [7.42, 43.74],
        [7.42, 43.73],
    ]
    found = detect(points, "ds-test", idx, TunnelParams(minLengthM=100))

    assert len(found) == 2
    assert found[0]["endKm"] < found[1]["startKm"]
    assert found[0]["lengthM"] >= 1111.0
    assert found[1]["lengthM"] >= 1111.0


# --- _check_altimetric ------------------------------------------------------

def test_altimetric_no_ele():
    points = [[7.0, 43.0], [7.1, 43.1]]
    assert _check_altimetric(points, 0.0, 1.0, 30.0) is None


def test_altimetric_monotone():
    # 3 points avec élévation croissante sur le tunnel
    points = [
        [7.0, 43.0, 100.0],
        [7.0, 43.01, 110.0],
        [7.0, 43.02, 120.0],
    ]
    assert _check_altimetric(points, 0.0, 2.3, 30.0) is True


def test_altimetric_anomaly():
    # Pic d'altitude au milieu → incohérent
    points = [
        [7.0, 43.0, 100.0],
        [7.0, 43.01, 500.0],  # pic
        [7.0, 43.02, 120.0],
    ]
    assert _check_altimetric(points, 0.0, 2.3, 30.0) is False


# --- Validation -------------------------------------------------------------

def test_moins_de_2_points():
    idx = _index(_group("g-1", "T", [100]))
    with pytest.raises(ValueError):
        detect([[7.0, 43.0]], "ds-test", idx, TunnelParams())
        
