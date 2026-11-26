"""Tests unitaires pour app/communes.py."""
import math

import pytest
from shapely.geometry import Polygon

from app.communes import (
    CommuneIndex,
    CommuneParams,
    haversine_km,
    passage_communes,
)


# --- Fixtures géométriques simples -----------------------------------------

def _box(x0, y0, x1, y1):
    return Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _index(*relations):
    return CommuneIndex.from_relations(list(relations))


def _rel(name, level, country, geom):
    return {"name": name, "admin_level": level, "country": country, "geometry": geom}


# --- Haversine --------------------------------------------------------------

def test_haversine_zero():
    assert haversine_km([7.0, 43.0], [7.0, 43.0]) == 0.0


def test_haversine_known():
    # Nice (7.26, 43.70) → Monaco (7.42, 43.73) ≈ 13.3 km (à vol d'oiseau)
    d = haversine_km([7.26, 43.70], [7.42, 43.73])
    assert 13.0 < d < 13.6

# --- Cas simple -------------------------------------------------------------

def test_passage_simple():
    nice = _box(7.0, 43.0, 7.5, 43.5)
    monaco = _box(7.5, 43.0, 8.0, 43.5)
    idx = _index(
        _rel("Nice", "8", "FR", nice),
        _rel("Monaco", "8", "MC", monaco),
    )
    # Trace horizontale de 7.1 à 7.9, à lat 43.2
    points = [[7.1, 43.2], [7.9, 43.2]]
    passages = passage_communes(points, idx, CommuneParams())

    assert len(passages) == 2
    assert passages[0]["commune"] == "Nice"
    assert passages[0]["passage"] == 1
    assert passages[0]["nb_passages_total"] == 1
    assert passages[1]["commune"] == "Monaco"
    assert passages[1]["passage"] == 1
    # Continuité : km_sortie(Nice) == km_entree(Monaco)
    assert passages[0]["km_sortie"] == passages[1]["km_entree"]


# --- Filtre min_segment_km (A8) --------------------------------------------

def test_filtre_min_segment():
    nice = _box(7.0, 43.0, 7.5, 43.5)
    tiny = _box(7.5, 43.0, 7.5001, 43.5)   # ~10 m de large
    monaco = _box(7.5001, 43.0, 8.0, 43.5)
    idx = _index(
        _rel("Nice", "8", "FR", nice),
        _rel("Tiny", "8", "FR", tiny),
        _rel("Monaco", "8", "MC", monaco),
    )
    points = [[7.1, 43.2], [7.9, 43.2]]
    params = CommuneParams(minSegmentKm=0.05)  # 50 m
    passages = passage_communes(points, idx, params)

    noms = [p["commune"] for p in passages]
    assert "Tiny" not in noms, "passage < minSegmentKm doit être filtré"
    assert "Nice" in noms
    assert "Monaco" in noms


# --- Fusion gap < 50 m (A9) ------------------------------------------------

def test_fusion_gap_10m():
    # Nice - Monaco(~8m, filtré par minSegmentKm) - Nice
    nice_a = _box(7.0, 43.0, 7.5, 43.5)
    monaco = _box(7.5, 43.0, 7.5001, 43.5)   # ~8 m
    nice_b = _box(7.5001, 43.0, 8.0, 43.5)
    idx = _index(
        _rel("Nice", "8", "FR", nice_a),
        _rel("Nice", "8", "FR", nice_b),
        _rel("Monaco", "8", "MC", monaco),
    )
    points = [[7.1, 43.2], [7.9, 43.2]]
    # minSegmentKm=0.02 (20 m) filtre Monaco (~8 m)
    params = CommuneParams(minSegmentKm=0.02, gapMaxM=50.0)
    passages = passage_communes(points, idx, params)

    noms = [p["commune"] for p in passages]
    assert noms == ["Nice"], f"attendu ['Nice'], obtenu {noms}"
    assert passages[0]["longueur_km"] > 0.5


def test_pas_de_fusion_si_intermediaire_garde():
    # Nice - Monaco(~8m, gardé car minSegmentKm=0) - Nice
    nice_a = _box(7.0, 43.0, 7.5, 43.5)
    monaco = _box(7.5, 43.0, 7.5001, 43.5)
    nice_b = _box(7.5001, 43.0, 8.0, 43.5)
    idx = _index(
        _rel("Nice", "8", "FR", nice_a),
        _rel("Nice", "8", "FR", nice_b),
        _rel("Monaco", "8", "MC", monaco),
    )
    points = [[7.1, 43.2], [7.9, 43.2]]
    params = CommuneParams(minSegmentKm=0.0, gapMaxM=50.0)
    passages = passage_communes(points, idx, params)

    noms = [p["commune"] for p in passages]
    assert noms == ["Nice", "Monaco", "Nice"], f"obtenu {noms}"

def test_pas_de_fusion_gap_200m():
    # Même topologie mais Monaco fait 200 m de large
    nice_a = _box(7.0, 43.0, 7.5, 43.5)
    monaco = _box(7.5, 43.0, 7.502, 43.5)    # ~200 m
    nice_b = _box(7.502, 43.0, 8.0, 43.5)
    idx = _index(
        _rel("Nice", "8", "FR", nice_a),
        _rel("Nice", "8", "FR", nice_b),
        _rel("Monaco", "8", "MC", monaco),
    )
    points = [[7.1, 43.2], [7.9, 43.2]]
    params = CommuneParams(minSegmentKm=0.001, gapMaxM=50.0)
    passages = passage_communes(points, idx, params)

    noms = [p["commune"] for p in passages]
    assert noms == ["Nice", "Monaco", "Nice"], f"obtenu {noms}"
    # Nice apparaît deux fois → passage 1 et 2
    nice_passages = [p for p in passages if p["commune"] == "Nice"]
    assert [p["passage"] for p in nice_passages] == [1, 2]
    assert all(p["nb_passages_total"] == 2 for p in nice_passages)


# --- Boucles et référence linéaire ----------------------------------------

def _assert_intervals_valides(passages, points):
    total_km = sum(
        haversine_km(points[i - 1], points[i])
        for i in range(1, len(points))
    )
    for passage in passages:
        assert 0.0 <= passage["km_entree"] <= passage["km_sortie"]
        assert passage["km_sortie"] <= total_km + 0.001

    for commune in {p["commune"] for p in passages}:
        passages_commune = [p for p in passages if p["commune"] == commune]
        for i, a in enumerate(passages_commune):
            for b in passages_commune[i + 1:]:
                chevauchement = (
                    min(a["km_sortie"], b["km_sortie"])
                    - max(a["km_entree"], b["km_entree"])
                )
                assert chevauchement <= 0.001, (
                    f"passages imbriqués pour {commune}: {a}, {b}"
                )


def test_boucle_debut_fin_meme_commune_non_fusionnee():
    # Le départ et le retour traversent la même zone, mais sur deux arêtes
    # distinctes. La projection globale les confondrait.
    depart_arrivee = _box(7.0, 43.0, 7.005, 43.005)
    idx = _index(_rel("Boucle", "8", "FR", depart_arrivee))
    points = [
        [7.002, 43.002],
        [7.020, 43.002],
        [7.020, 43.020],
        [7.002, 43.020],
        [7.002, 43.002],
    ]

    passages = passage_communes(points, idx, CommuneParams())

    assert len(passages) == 2, passages
    assert [p["passage"] for p in passages] == [1, 2]
    assert all(p["nb_passages_total"] == 2 for p in passages)
    assert not any(p["ambiguous"] for p in passages)
    assert passages[0]["km_entree"] == 0.0
    assert passages[0]["km_sortie"] < 1.0
    assert passages[1]["km_entree"] > 5.0
    _assert_intervals_valides(passages, points)


def test_boucle_trois_points_conserve_segment_retour():
    depart_arrivee = _box(7.0, 43.0, 7.005, 43.005)
    idx = _index(_rel("Boucle", "8", "FR", depart_arrivee))
    points = [
        [7.002, 43.002],
        [7.020, 43.020],
        [7.003, 43.003],
    ]

    passages = passage_communes(points, idx, CommuneParams())

    assert len(passages) == 2, passages
    assert passages[0]["km_entree"] == 0.0
    assert passages[1]["passage"] == 2
    _assert_intervals_valides(passages, points)


def test_boucle_entierement_dans_commune():
    commune = _box(6.99, 42.99, 7.03, 43.03)
    idx = _index(_rel("Boucle", "8", "FR", commune))
    points = [
        [7.002, 43.002],
        [7.020, 43.002],
        [7.020, 43.020],
        [7.002, 43.020],
        [7.002, 43.002],
    ]
    total_km = sum(
        haversine_km(points[i - 1], points[i])
        for i in range(1, len(points))
    )

    passages = passage_communes(points, idx, CommuneParams())

    assert len(passages) == 1, passages
    assert passages[0]["km_entree"] == 0.0
    assert passages[0]["km_sortie"] == pytest.approx(total_km, abs=0.001)
    assert passages[0]["longueur_km"] == pytest.approx(total_km, abs=0.001)
    _assert_intervals_valides(passages, points)


def test_fragments_denses_reassembles_avant_filtre_longueur():
    # Chaque arête mesure < 5 m, mais leur ensemble parcourt une commune.
    centre_lon, centre_lat = 7.05, 43.05
    rayon = 0.0005
    points = [
        [
            centre_lon + rayon * math.cos(2 * math.pi * i / 100),
            centre_lat + rayon * math.sin(2 * math.pi * i / 100),
        ]
        for i in range(101)
    ]
    commune = _box(7.049, 43.049, 7.051, 43.051)
    idx = _index(_rel("Boucle", "8", "FR", commune))

    passages = passage_communes(points, idx, CommuneParams())

    assert len(passages) == 1, passages
    assert passages[0]["km_entree"] == 0.0
    assert passages[0]["km_sortie"] > CommuneParams().min_segment_km
    _assert_intervals_valides(passages, points)


def test_relations_dupliquees_meme_nom_dedupliquees():
    commune = _box(7.0, 43.0, 7.1, 43.1)
    idx = _index(
        _rel("Doublon", "8", "FR", commune),
        _rel("Doublon", "8", "FR", commune),
    )
    points = [[7.02, 43.05], [7.08, 43.05]]

    passages = passage_communes(points, idx, CommuneParams())

    assert len(passages) == 1, passages
    assert passages[0]["commune"] == "Doublon"
    assert passages[0]["longueur_km"] == pytest.approx(
        haversine_km(points[0], points[1]), abs=0.001)


# --- Filtre mapping pays (A5) ----------------------------------------------

def test_mapping_pays_italie():
    # Sans adminLevel forcé, une relation "IT" de niveau 8 doit être retenue
    it_commune = _box(7.0, 43.0, 7.5, 43.5)
    idx = _index(_rel("Vintimille", "8", "IT", it_commune))
    points = [[7.1, 43.2], [7.4, 43.2]]
    passages = passage_communes(points, idx, CommuneParams())
    assert len(passages) == 1


def test_adminlevel_force_ignore_mapping():
    # adminLevel="6" force le filtre sur le niveau 6, pas sur le mapping pays
    dep = _box(7.0, 43.0, 7.5, 43.5)
    idx = _index(
        _rel("Alpes-Maritimes", "6", "FR", dep),
        _rel("Nice", "8", "FR", dep),
    )
    points = [[7.1, 43.2], [7.4, 43.2]]
    params = CommuneParams(adminLevel="6")
    passages = passage_communes(points, idx, params)
    assert len(passages) == 1
    assert passages[0]["commune"] == "Alpes-Maritimes"


# --- Ambiguous -------------------------------------------------------------

def test_ambiguous_chevauchement():
    a = _box(7.0, 43.0, 7.5, 43.5)
    b = _box(7.4, 43.0, 8.0, 43.5)   # chevauchement 7.4→7.5
    idx = _index(
        _rel("A", "8", "FR", a),
        _rel("B", "8", "FR", b),
    )
    points = [[7.0, 43.2], [7.9, 43.2]]
    passages = passage_communes(points, idx, CommuneParams())
    assert all(p["ambiguous"] for p in passages), "chevauchement doit marquer ambiguous"


# --- Cas dégénérés ----------------------------------------------------------

def test_moins_de_2_points():
    idx = _index(_rel("X", "8", "FR", _box(7.0, 43.0, 8.0, 44.0)))
    with pytest.raises(ValueError):
        passage_communes([[7.1, 43.2]], idx, CommuneParams())


def test_trace_hors_communes():
    idx = _index(_rel("X", "8", "FR", _box(7.0, 43.0, 7.5, 43.5)))
    points = [[9.0, 45.0], [9.1, 45.1]]
    assert passage_communes(points, idx, CommuneParams()) == []


def test_points_identiques():
    idx = _index(_rel("X", "8", "FR", _box(7.0, 43.0, 8.0, 44.0)))
    points = [[7.1, 43.2], [7.1, 43.2]]
    assert passage_communes(points, idx, CommuneParams()) == []

