"""Ruta de reaparición (docs/planes/2026-12-21-ruta-de-reaparicion.md).

Junta por cercanía los nodos de GatherMate2 y lo apuntado en el juego (farm_picks: dónde y cuándo se recogió cada nodo
y se saqueó cada criatura), y de cada grupo saca lo que vale una pasada, cada cuánto vuelve a salir y el orden de la
vuelta. Lo escribe oroboros_farm.py en Farmeo.lua (bloque `ruta`) y lo lee Oroboros/Ruta.lua, que lleva los
temporizadores y elige la siguiente parada.

Los números son de código; nada de esto actúa en el juego.
"""
import json
import math
import os
import sqlite3

RADIUS = 80                     # yardas: lo que está más cerca que esto es el mismo grupo
DEFAULT_SIZE = (3500, 2333)     # mapa sin tamaño conocido: una zona corriente del clásico (80 yardas ≈ 2,3 % del ancho)
PASS_GAP = 240                  # s: recogidas del mismo grupo más juntas que esto son la misma pasada
RESPAWN = {"n": 600, "k": 360}  # s: reaparición supuesta de un grupo de nodos y de uno de criaturas
RESPAWN_MIN, RESPAWN_MAX = 120, 3600
RESPAWN_GAPS = 3                # huecos entre pasadas que hacen falta para proponer un tiempo propio
ALIVE = 0.3                     # sin datos propios: parte de los nodos conocidos del grupo que hay a la vez
KILL_SECS = 60                  # lo que cuesta una criatura (ir, matar y saquear) para decidir si entra en la ruta
TOP_ITEMS = 3


def size(mapid, sizes):
    """(ancho, alto, conocido) del mapa en yardas. `sizes`: {mapa: {"w", "h"}} medido en el juego."""
    s = (sizes or {}).get(mapid) or (sizes or {}).get(str(mapid))
    if s and s.get("w") and s.get("h"):
        return s["w"], s["h"], True
    return DEFAULT_SIZE + (False,)


def dist(a, b, w, h):
    """Yardas entre dos puntos con x, y de 0 a 1."""
    return math.hypot((a["x"] - b["x"]) * w, (a["y"] - b["y"]) * h)


def cluster(points, w, h, radius=RADIUS):
    """Grupos de puntos ({"x", "y", …}) por cercanía: [[puntos]]. Cada punto va al grupo cuyo centro tiene a menos de
    `radius`; después se reasigna al centro más cercano, para que el resultado no dependa del orden."""
    centers = []
    for p in sorted(points, key=lambda p: (p["x"], p["y"])):
        best = None
        for c in centers:
            d = math.hypot((c[0] / c[2] - p["x"]) * w, (c[1] / c[2] - p["y"]) * h)
            if d < radius and (best is None or d < best[0]):
                best = (d, c)
        if best:
            c = best[1]
            c[0] += p["x"]; c[1] += p["y"]; c[2] += 1
        else:
            centers.append([p["x"], p["y"], 1])
    mids = [{"x": c[0] / c[2], "y": c[1] / c[2]} for c in centers]
    groups = [[] for _ in mids]
    for p in points:
        i = min(range(len(mids)), key=lambda i: dist(mids[i], p, w, h))
        groups[i].append(p)
    return [g for g in groups if g]


def passes(picks, gap=PASS_GAP):
    """Las recogidas de un grupo, por pasadas: [[apuntes]] ordenadas por hora."""
    out = []
    for p in sorted(picks, key=lambda p: p["t"]):
        if out and p["t"] - out[-1][-1]["t"] <= gap:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def respawn(picks, kind):
    """(segundos, propio) entre dos pasadas con botín en el mismo grupo. Cada hueco entre dos pasadas propias es un
    máximo de la reaparición; se propone el segundo más corto (uno solo puede ser casualidad). Sin huecos bastantes,
    None: lo decide el mapa o el valor supuesto."""
    ps = passes(picks)
    gaps = sorted(b[0]["t"] - a[-1]["t"] for a, b in zip(ps, ps[1:]))
    gaps = [g for g in gaps if g >= RESPAWN_MIN]
    if len(gaps) < RESPAWN_GAPS:
        return None
    return max(RESPAWN_MIN, min(RESPAWN_MAX, gaps[1]))


def pick_value(p, val):
    return (p.get("copper") or 0) + sum(q * (val(i) or 0) for i, q in p["items"].items())


def worth_npcs(picks, val, rate_gph):
    """Criaturas que entran en la ruta: las que por muerte dan al menos lo que el ritmo de farmeo en KILL_SECS."""
    by = {}
    for p in picks:
        if p["kind"] == "k":
            v, n = by.get(p["id"], (0.0, 0))
            by[p["id"]] = (v + pick_value(p, val), n + 1)
    floor = (rate_gph or 0) * KILL_SECS / 3600
    return {npc for npc, (v, n) in by.items() if n and v / n >= floor}


def _top(picks, val):
    qty = {}
    for p in picks:
        for i, q in p["items"].items():
            qty[i] = qty.get(i, 0) + q
    return [i for i, _ in sorted(qty.items(), key=lambda kv: -kv[1] * (val(kv[0]) or 0))[:TOP_ITEMS]]


def _group(kind, members, w, h, val, node_items, prof=None):
    own = [p for p in members if "t" in p]
    gm = [p for p in members if "t" not in p]
    known = {}                  # lo que darían los nodos conocidos, según el botín de cada tipo (si se sabe)
    for p in gm:
        for i, q in ((node_items(p["type"]) if node_items else None) or {}).items():
            known[i] = known.get(i, 0) + q
    g = {"x": round(sum(p["x"] for p in members) / len(members), 4),
         "y": round(sum(p["y"] for p in members) / len(members), 4),
         "kind": kind, "prof": prof, "gm": len(gm), "own": len(own), "src": "both" if own and gm else "own" if own else "gm",
         "items": _top(own, val), "respawn": None, "respawn_own": False, "value": None,
         "types": sorted({p["type"] for p in gm}), "ids": sorted({p["id"] for p in own if p.get("id")}),
         "gm_value": sum(q * (val(i) or 0) for i, q in known.items())}
    if not own:
        g["items"] = [i for i, _ in sorted(known.items(), key=lambda kv: -kv[1] * (val(kv[0]) or 0))[:TOP_ITEMS]]
    if own:
        ps = passes(own)
        g["value"] = sum(pick_value(p, val) for p in own) / len(ps)
        g["passes"] = len(ps)
        g["per_pass"] = len(own) / len(ps)
        r = respawn(own, kind)
        if r:
            g["respawn"], g["respawn_own"] = r, True
    return g


def order(groups, w, h):
    """Vuelta por todos los grupos: vecino más cercano desde el de más al norte y al oeste, y mejora por intercambio
    de tramos (2-opt). Devuelve los índices en orden."""
    n = len(groups)
    if n < 3:
        return list(range(n))
    d = [[dist(a, b, w, h) for b in groups] for a in groups]
    left = set(range(n))
    cur = min(left, key=lambda i: (groups[i]["y"], groups[i]["x"]))
    tour = [cur]
    left.discard(cur)
    while left:
        cur = min(left, key=lambda j: d[cur][j])
        tour.append(cur)
        left.discard(cur)
    better = True
    while better:
        better = False
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                a, b, c, e = tour[i - 1], tour[i], tour[j], tour[(j + 1) % n]
                if d[a][c] + d[b][e] < d[a][b] + d[c][e] - 1e-9:
                    tour[i:j + 1] = reversed(tour[i:j + 1])
                    better = True
    return tour


def build_map(mapid, gm_points, picks, sizes, val, rate_gph=None, node_items=None, default_prof="herb"):
    """La ruta de un mapa: {"w", "h", "sized", "groups": [...], "order": [...]}.
    gm_points: [(x, y, tipo)] de GatherMate2; picks: apuntes de ese mapa ({t, x, y, kind, id, copper, items});
    node_items(tipo) → {objeto: cantidad} por nodo de ese tipo, o None si no se sabe."""
    w, h, sized = size(mapid, sizes)
    # gm_points: lista (una sola profesión) o {profesión: lista}. Hierbas y minerales van en grupos aparte: no todos
    # los personajes recogen las dos cosas. Un apunte propio es de la profesión del nodo conocido más cercano.
    by_prof = gm_points if isinstance(gm_points, dict) else {default_prof: gm_points or []}
    nodes = {prof: [{"x": x, "y": y, "type": t} for x, y, t in pts] for prof, pts in by_prof.items()}
    for p in picks:
        if p["kind"] != "n":
            continue
        near = min(((dist(p, q, w, h), prof) for prof, pts in nodes.items() for q in pts if "t" not in q), default=None)
        nodes.setdefault(near[1] if near and near[0] <= 2 * RADIUS else default_prof, []).append(p)
    keep = worth_npcs(picks, val, rate_gph)
    mobs = [p for p in picks if p["kind"] == "k" and p["id"] in keep]
    groups = [_group("n", m, w, h, val, node_items, prof) for prof, pts in sorted(nodes.items()) for m in cluster(pts, w, h)]
    groups += [_group("k", m, w, h, val, None) for m in cluster(mobs, w, h)]
    for kind, prof in [("n", prof) for prof in sorted(nodes)] + [("k", None)]:
        same = [g for g in groups if g["kind"] == kind and g["prof"] == prof]
        known = sorted(g["respawn"] for g in same if g["respawn"])
        # reaparición del mapa: la mediana de los grupos que la tienen; si ninguno, la supuesta
        fallback = known[len(known) // 2] if known else RESPAWN[kind]
        ownv = [g for g in same if g["value"] is not None]
        # nodos que hay a la vez, de los conocidos: lo que sale por pasada en los grupos con datos
        both = [g for g in ownv if g["gm"]]
        alive = (sum(g["per_pass"] for g in both) / sum(g["gm"] for g in both)) if both else ALIVE
        per_node = (sum(g["value"] / g["per_pass"] for g in ownv) / len(ownv)) if ownv else None
        for g in same:
            if not g["respawn"]:
                g["respawn"] = fallback
            if g["value"] is None:      # solo GatherMate2: lo que vale un nodo por los que suele haber a la vez
                each = (g["gm_value"] / g["gm"]) if g["gm_value"] else (per_node or 0)
                g["value"] = max(1.0, each) * max(1.0, g["gm"] * min(1.0, alive))     # sin precio: 1 cobre por nodo
    return {"w": w, "h": h, "sized": sized, "groups": groups, "order": order(groups, w, h)}


def read_picks(archive, market):
    """({mapa: [apuntes]}, {mapa: {"w", "h"}}) del archivo. Vacío si el archivo es anterior a los apuntes."""
    picks, sizes = {}, {}
    if not archive or not os.path.exists(archive):
        return picks, sizes
    con = sqlite3.connect(archive)
    try:
        row = con.execute("SELECT value FROM meta WHERE key = 'farm_mapsize'").fetchone()
        if row:
            sizes = {int(k): v for k, v in json.loads(row[0]).items()}
        for t, m, x, y, kind, pid, copper, items in con.execute(
                "SELECT p.t, p.map, p.x, p.y, p.kind, p.id, p.copper, p.items FROM farm_picks p "
                "JOIN markets k ON k.market_id = p.market_id WHERE k.key = ? ORDER BY p.t", (market,)):
            picks.setdefault(m, []).append({"t": t, "x": x, "y": y, "kind": kind, "id": pid, "copper": copper or 0,
                                            "items": {int(i): q for i, q in json.loads(items or "{}").items()}})
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return picks, sizes


def build(points, picks, sizes, val, rate_gph=None, node_items=None, kinds=("herb", "mine"), maps=None):
    """{mapa: ruta} para los mapas con nodos de GatherMate2 de las profesiones `kinds` o con apuntes propios.
    points: gathermate.load_points; `maps` limita los mapas (None: todos)."""
    gm = {}
    for kind in kinds:
        for m, pts in ((points or {}).get(kind) or {}).items():
            gm.setdefault(m, {})[kind] = pts
    out = {}
    for m in sorted(set(gm) | set(picks or {})):
        if maps is not None and m not in maps:
            continue
        r = build_map(m, gm.get(m) or {}, (picks or {}).get(m) or [], sizes, val, rate_gph, node_items,
                      kinds[0] if kinds else "herb")
        if r["groups"]:
            out[m] = r
    return out


def lua_lines(ruta):
    """Las líneas del bloque `ruta` de Farmeo.lua. Por grupo: x, y, k (n nodo, k criatura), v cobre por pasada,
    r segundos de reaparición, s = 1 si el tiempo es supuesto, o origen (gm, own, both), p profesión (herb, mine; las
    criaturas no llevan), it objetos principales."""
    lines = ["ruta = {"]
    for m, r in sorted(ruta.items()):
        lines.append(f'[{m}] = {{ w = {int(r["w"])}, h = {int(r["h"])}, sized = {"true" if r["sized"] else "false"}, '
                     f'ord = {{{",".join(str(i + 1) for i in r["order"])}}}, g = {{')
        for g in r["groups"]:
            prof = 'p="%s",' % g["prof"] if g.get("prof") else ""
            lines.append(f'{{x={g["x"]:.4f},y={g["y"]:.4f},k="{g["kind"]}",v={int(round(g["value"]))},r={int(g["respawn"])},'
                         f's={0 if g["respawn_own"] else 1},o="{g["src"]}",{prof}it={{{",".join(str(i) for i in g["items"])}}}}},')
        lines.append("} },")
    lines.append("},")
    return lines
