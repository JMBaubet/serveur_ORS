"""Groupement des ways tunnel connectés en tunnels logiques.

Usage :
    osmium tags-filter <pbf> w/tunnel -f opl -o /tmp/tunnels.opl
    python3 group_tunnels.py /tmp/tunnels.opl tunnels-logiques.json

Format OPL : w<ID> v<ver> ... T<tags> N<n1,n2,...>
Sortie : liste de {groupId, name, wayIds} (wayIds sans préfixe w).
"""
import json
import sys
from pathlib import Path


def parse_opl(line: str):
    """Parse une ligne OPL de way. Retourne (way_id, nodes, tags) ou None."""
    fields = line.split()
    if not fields or not fields[0].startswith("w"):
        return None
    try:
        way_id = int(fields[0][1:])
    except ValueError:
        return None
    tags, nodes = {}, []
    for f in fields[1:]:
        if f.startswith("T"):
            for kv in f[1:].split(","):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    tags[k] = v
        elif f.startswith("N"):
            try:
                nodes = [int(n[1:]) for n in f[1:].split(",") if n.startswith("n")]
            except ValueError:
                nodes = []
    return way_id, nodes, tags


def group_tunnels(opl_in: Path, json_out: Path) -> None:
    ways: dict[int, dict] = {}
    node_to_ways: dict[int, list[int]] = {}

    with opl_in.open() as f:
        for line in f:
            parsed = parse_opl(line)
            if not parsed:
                continue
            way_id, nodes, tags = parsed
            tunnel = tags.get("tunnel")
            if "highway" not in tags or tunnel in (None, "", "no"):
                continue
            ways[way_id] = {"nodes": nodes, "tags": tags}
            for n in nodes:
                node_to_ways.setdefault(n, []).append(way_id)

    # Union-find sur les node IDs partagés
    parent = {wid: wid for wid in ways}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for wid_list in node_to_ways.values():
        for i in range(1, len(wid_list)):
            ra, rb = find(wid_list[0]), find(wid_list[i])
            if ra != rb:
                parent[rb] = ra

    groups: dict[int, list[int]] = {}
    for wid in ways:
        groups.setdefault(find(wid), []).append(wid)

    out = []
    for root, wids in groups.items():
        nom = next(
            (ways[w]["tags"].get("name") for w in wids
             if ways[w]["tags"].get("name")),
            None,
        )
        out.append({
            "groupId": f"g-{root}",
            "name": nom,
            "wayIds": [str(w) for w in wids],  # A2 : sans préfixe w
        })

    json_out.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"[group_tunnels] {len(out)} tunnel(s) logique(s) écrit(s) dans {json_out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: group_tunnels.py <input.opl> <output.json>", file=sys.stderr)
        sys.exit(1)
    group_tunnels(Path(sys.argv[1]), Path(sys.argv[2]))

