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

RADIUS = 120                    # yardas: lo que está más cerca que esto es el mismo grupo
DEFAULT_SIZE = (3500, 2333)     # mapa sin tamaño conocido: una zona corriente del clásico (80 yardas ≈ 2,3 % del ancho)
PASS_GAP = 240                  # s: recogidas del mismo grupo más juntas que esto son la misma pasada
RESPAWN = {"n": 600, "k": 360}  # s: reaparición supuesta de un grupo de nodos y de uno de criaturas
RESPAWN_MIN, RESPAWN_MAX = 120, 3600
RESPAWN_GAPS = 3                # huecos entre pasadas que hacen falta para proponer un tiempo propio
ALIVE = 0.3                     # sin datos propios: parte de los nodos conocidos del grupo que hay a la vez
KILL_SECS = 60                  # lo que cuesta una criatura (ir, matar y saquear) para decidir si entra en la ruta
TOP_ITEMS = 3
# Nodos que no se pueden rondar: salen de uno en uno, tardan una hora y cada vez en un sitio distinto de entre muchos.
# Haber cogido uno en un punto no dice nada de ese punto, y con el precio que tienen arrastraban toda la ruta de uno
# a otro saltándose lo demás. Van en grupos aparte («rare»): sus puntos conocidos (GatherMate2, aunque el resto de
# la ruta use solo datos propios, y donde se ha cogido alguno), cada uno con la parte que le toca del premio:
# precio × ROAM_UP / número de puntos del mapa. Así la ruta pasa por ellos cuando pillan de camino, sin perseguirlos.
ROAMING_NODES = {176589}        # Loto negro
ROAMING_ITEMS = {13468}
ROAM_UP = 0.25                  # parte del tiempo que hay uno sin coger en el mapa (supuesto: hay competencia)
ROAM_RESPAWN = 3600
# Forma de cada grupo con datos propios, por lo recogido en él (22/12):
#   f punto fijo: siempre sale en el mismo sitio · z zona: una planta por pasada, cada vez en un sitio ·
#   c racimo: suelen salir varias a la vez · u sin clasificar: una sola recogida, aún no se sabe
SPOT = 25                       # yardas: dos recogidas más cerca que esto son el mismo punto de aparición
CLUSTER_PER_PASS = 1.5          # plantas por pasada a partir de las que un grupo es un racimo
POOL = 300                      # yardas: la misma planta más cerca que esto, de una en una, es un solo nodo
RAD_MIN = 15                    # radio mínimo de un grupo, en yardas


def shape(own, w, h):
    """De las recogidas propias de un grupo: {"type", "spots": [(x, y)], "n" plantas esperadas por pasada,
    "rad" yardas del centro al punto más lejano, "cx", "cy" centro de lo recogido}."""
    spots = [(sum(p["x"] for p in m) / len(m), sum(p["y"] for p in m) / len(m)) for m in cluster(own, w, h, SPOT)]
    spots.sort()
    ps = passes(own)
    per = len(own) / len(ps)
    cx, cy = sum(p["x"] for p in own) / len(own), sum(p["y"] for p in own) / len(own)
    if per >= CLUSTER_PER_PASS:
        kind = "c"
    elif len(ps) < 2:
        kind = "u"
    elif len(spots) == 1:
        kind = "f"
    else:
        kind = "z"
    rad = max([RAD_MIN] + [math.hypot((x - cx) * w, (y - cy) * h) for x, y in spots])
    return {"type": kind, "spots": spots, "n": max(1, int(per + 0.5)), "rad": rad, "cx": cx, "cy": cy}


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
        if kind == "n":
            sh = shape(own, w, h)
            g["shape"], g["spots"], g["n"], g["rad"] = sh["type"], sh["spots"], sh["n"], sh["rad"]
            g["x"], g["y"] = round(sh["cx"], 4), round(sh["cy"], 4)      # el centro, donde tú has recogido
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
    def roam_pick(p):
        return p["kind"] == "n" and (p.get("id") in ROAMING_NODES or bool(ROAMING_ITEMS & {int(i) for i in p["items"]}))
    roam = [dict(p, prof=default_prof) for p in picks if roam_pick(p)]
    picks = [p for p in picks if not roam_pick(p)]

    def roams(t):
        return bool(ROAMING_ITEMS & {int(i) for i in ((node_items(t) if node_items else None) or {})})
    # gm_points: lista (una sola profesión) o {profesión: lista}. Hierbas y minerales van en grupos aparte: no todos
    # los personajes recogen las dos cosas. Un apunte propio es de la profesión del nodo conocido más cercano.
    by_prof = gm_points if isinstance(gm_points, dict) else {default_prof: gm_points or []}
    roam += [{"x": x, "y": y, "type": t, "prof": prof} for prof, pts in by_prof.items() for x, y, t in pts if roams(t)]
    nodes = {prof: [{"x": x, "y": y, "type": t} for x, y, t in pts if not roams(t)] for prof, pts in by_prof.items()}
    mine = {}                   # recogidas propias por profesión
    for p in picks:
        if p["kind"] != "n":
            continue
        near = min(((dist(p, q, w, h), prof) for prof, pts in nodes.items() for q in pts if "t" not in q), default=None)
        mine.setdefault(near[1] if near and near[0] <= 2 * RADIUS else default_prof, []).append(p)
    # La misma planta en un radio de POOL yardas, de la que solo coges una por pasada, es un único nodo que salta de
    # sitio (así van en el servidor: un grupo de puntos del que salen unos pocos a la vez). Va en un solo grupo, una
    # zona ancha, y no en uno por sitio.
    pooled = []
    for prof, ps in sorted(mine.items()):
        rest, by_id = [], {}
        for p in ps:
            by_id.setdefault(p.get("id"), []).append(p)
        for nid, same in by_id.items():
            for m in (cluster(same, w, h, POOL) if nid else [same]):
                pas = passes(m)
                if nid and len(pas) >= 2 and all(len(pp) == 1 for pp in pas):
                    pooled.append((prof, m))
                else:
                    rest += m
        nodes.setdefault(prof, []).extend(rest)
    keep = worth_npcs(picks, val, rate_gph)
    mobs = [p for p in picks if p["kind"] == "k" and p["id"] in keep]
    groups = [_group("n", m, w, h, val, node_items, prof) for prof, pts in sorted(nodes.items()) for m in cluster(pts, w, h)]
    for prof, m in pooled:
        g = _group("n", m, w, h, val, node_items, prof)
        g["pool"] = True
        groups.append(g)
    groups += [_group("k", m, w, h, val, None) for m in cluster(mobs, w, h)]
    # Loto negro: cada punto conocido lleva su parte del premio. Si cae en un grupo con datos propios, se la suma a
    # ese grupo (un grupo es un sitio, no un tipo de planta: no hace falta otro grupo encima); el resto va en grupos
    # aparte («rare»), que entran en la ruta aunque solo vengan de GatherMate2.
    item = sorted(ROAMING_ITEMS)[0]
    share = (val(item) or 0) * ROAM_UP / len(roam) if roam else 0
    loose = []
    for p in roam:
        home = min((g for g in groups if g["kind"] == "n" and g["prof"] == p["prof"] and g["own"]),
                   key=lambda g: dist(g, p, w, h), default=None)
        if home and dist(home, p, w, h) <= RADIUS:
            home["value"] = (home["value"] or 0) + share
            home["roam"] = home.get("roam", 0) + 1
            if item not in home["items"]:
                home["items"] = (home["items"] + [item])[:TOP_ITEMS + 1]
        else:
            loose.append(p)
    for m in (cluster(loose, w, h) if loose else []):
        own, gm = [p for p in m if "t" in p], [p for p in m if "t" not in p]
        groups.append({"x": round(sum(p["x"] for p in m) / len(m), 4), "y": round(sum(p["y"] for p in m) / len(m), 4),
                       "kind": "n", "prof": m[0]["prof"], "gm": len(gm), "own": len(own), "src": "own" if own else "gm",
                       "items": [item], "respawn": ROAM_RESPAWN, "respawn_own": False, "rare": True,
                       "value": max(1.0, share * len(m)),
                       "types": sorted({p["type"] for p in gm}), "ids": sorted({p["id"] for p in own if p.get("id")}),
                       "gm_value": 0, "passes": 0, "per_pass": 0})
    for kind, prof in [("n", prof) for prof in sorted(nodes)] + [("k", None)]:
        same = [g for g in groups if g["kind"] == kind and g["prof"] == prof and not g.get("rare")]
        known = sorted(g["respawn"] for g in same if g["respawn"])
        # reaparición del mapa: la mediana de los grupos que la tienen; si ninguno, la supuesta
        fallback = known[len(known) // 2] if known else RESPAWN[kind]
        ownv = [g for g in same if g["value"] is not None and g["per_pass"]]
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


# La reaparición es una horquilla. Sin medir, la de las hierbas y vetas va de 3 a 15 minutos: 15 es lo que traen en
# AzerothCore (`gameobject.spawntimesecs` = 900, en grupos compartidos de los que salen unos pocos a la vez), y 3
# porque en Forever un mismo punto ha dado planta a los 2,9 y a los 4,2 minutos de recogerlo (22/12, datos propios).
RESPAWN_RANGE = {"n": (180, 900)}
MEASURED_LO = 0.8               # con la reaparición medida por pasadas, el mínimo es esta parte de ella


def resp_range(g):
    """(mínimo, máximo) en segundos de la reaparición de un grupo, para el juego."""
    r = int(g["respawn"])
    if g.get("respawn_own"):
        return int(r * MEASURED_LO), r
    if g.get("rare") or g["kind"] not in RESPAWN_RANGE:
        return int(r * MEASURED_LO), r
    return RESPAWN_RANGE[g["kind"]]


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
            if g.get("rare"):
                prof += "rare=1,"
            if g.get("shape"):
                prof += 't="%s",n=%d,rad=%d,pts={%s},' % (g["shape"], g["n"], int(round(g["rad"])),
                                                         ",".join("{%.4f,%.4f}" % s for s in g["spots"]))
            lo, hi = resp_range(g)
            prof += "r0=%d," % lo
            lines.append(f'{{x={g["x"]:.4f},y={g["y"]:.4f},k="{g["kind"]}",v={int(round(g["value"]))},r={hi},'
                         f's={0 if g["respawn_own"] else 1},o="{g["src"]}",{prof}it={{{",".join(str(i) for i in g["items"])}}}}},')
        lines.append("} },")
    lines.append("},")
    return lines
