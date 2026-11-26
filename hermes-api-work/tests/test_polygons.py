"""Tests de la suppression de la notion de couleur des polygones."""
import json

from app import config, polygons
from app.models import PolygonCreate


GEOMETRY = {
    "type": "Polygon",
    "coordinates": [[
        [7.0, 43.0],
        [7.1, 43.0],
        [7.1, 43.1],
        [7.0, 43.0],
    ]],
}


def test_polygon_create_no_longer_exposes_color(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "POLYGONS_DIR", tmp_path)
    obj = polygons.create_polygon("z1", "Zone 1", GEOMETRY)
    assert "color" not in obj
    assert "color" not in polygons.get_polygon("z1")


def test_legacy_color_is_ignored_and_removed_on_rewrite(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "POLYGONS_DIR", tmp_path)
    obj = polygons.create_polygon("z1", "Zone 1", GEOMETRY)
    obj["color"] = "#123456"
    (tmp_path / "z1.geojson").write_text(json.dumps(obj))

    assert "color" not in polygons.get_polygon("z1")
    replaced = polygons.replace_polygon("z1", "Zone 2", GEOMETRY)
    assert "color" not in replaced
    stored = json.loads((tmp_path / "z1.geojson").read_text())
    assert "color" not in stored


def test_polygon_request_ignores_legacy_color():
    payload = PolygonCreate(
        id="z1",
        name="Zone 1",
        geometry=GEOMETRY,
        color="#123456",
    )
    assert not hasattr(payload, "color")
