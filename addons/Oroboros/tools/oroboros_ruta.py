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
import time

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
# Loto negro de regalo: en Forever las hierbas altas dan a veces un loto además de lo suyo (visto el 22/12 en dos
# Gromsanguinas; en los reinos Aniversario pasa con estas seis desde abril de 2025). Ese loto no es del sitio donde
# salió: se reparte entre todos los nodos de esas hierbas, con la frecuencia medida en las recogidas propias.
LOTUS_HERBS = {142145, 176583, 176584, 176586, 176587, 176588}   # Gromsanguina, Sansam dorado, Hojasueño,
                                                                  # Salviargenta de montaña, Flor de peste, Setelo
LOTUS_MIN = 50                  # recogidas de esas hierbas para dar la frecuencia por medida
ROAM_UP = 0.25                  # parte del tiempo que hay uno sin coger en el mapa (supuesto: hay competencia)
ROAM_RESPAWN = 3600
# Forma de cada grupo con datos propios, por lo recogido en él (22/12):
#   f punto fijo: siempre sale en el mismo sitio · z zona: una planta por pasada, cada vez en un sitio ·
#   c racimo: suelen salir varias a la vez · u sin clasificar: una sola recogida, aún no se sabe
SPOT = 25                       # yardas: dos recogidas más cerca que esto son el mismo punto de aparición
CLUSTER_PER_PASS = 1.5          # plantas por pasada a partir de las que un grupo es un racimo
# Nodos (25/12, sustituye a «la misma planta en 300 yardas»): cada planta tiene su nodo en cada sitio. Ver `find_nodes`.
NODE = 120                      # yardas: un nodo que cambia de punto no se va más lejos que esto de su primer punto
SAME_PASS = 120                 # s: dos recogidas más juntas que esto estaban a la vez (menos que la reaparición mínima)
UNION_PASSES = 3                # pasadas que hacen falta para dar por bueno que varios puntos son un solo nodo
STOP = 80                       # yardas: los nodos más cerca que esto del centro se ven a la vez y son una parada
# Barrido (25/12): la vuelta no pasa por el centro de cada parada, sino por un punto desde el que se ve entera
SWEEP_REACH = 80                # yardas que alcanza el rastreo del minimapa (lo mismo que /oro ruta alcance)
SWEEP_MARGIN = 10               # yardas de margen: la parada entera queda a SWEEP_REACH - SWEEP_MARGIN del punto
# Nodos enlazados (25/12): varios nodos de la misma planta que comparten reaparición. Ver `find_links`.
LINK = 600                      # yardas: más lejos que esto no se mira si dos nodos están enlazados
LINK_GAP = 300                  # s: dos observaciones más juntas que esto son de la misma vuelta
LINK_LAPS = 8                   # vueltas en que hay que haber visto los dos para decidir
LINK_P = 0.05                   # enlazados si no coincidir nunca sería así de raro por casualidad
# Aprendizaje (25/12): la reaparición sale de lo observado, si acierta más que la supuesta. Ver `learn_resp`.
LEARN_MIN = 30                  # observaciones con hora de recogida conocida para dar un mapa por «medido»
LEARN_TEST = 0.3                # parte de las observaciones (las últimas) con que se comprueba lo aprendido
PARAMS_FILE = "ruta_params.json"
# Parámetros por mapa (25/12): lo que se puede fijar a mano en el editor (`params` de las ediciones) y sus límites
PARAM_LIMITS = {"node": (40, 300), "stop": (40, 150), "link_laps": (3, 50), "link_p": (0.001, 0.5)}
NODE_TRY = (60, 80, 100, 120, 150, 200)     # radios de nodo que se prueban contra tus recogidas
NODE_PICKS = 100                # recogidas de nodos en un mapa para probar otro radio que el de partida
OBS_STATES = ("h", "v", "o", "a")
RAD_MIN = 15                    # radio mínimo de un grupo, en yardas
MERGE = 60                      # yardas: dos grupos tuyos con el centro más cerca que esto son el mismo sitio
# La vuelta, en tiempo (23/12): lo que se tarda en recorrerla y lo que da, para casarla con la reaparición
SPEED = 14.0                    # yardas por segundo: montura épica
HANDLE = 6                      # s que se pasa en una parada (lo mismo que cuenta el juego)
PLANT_MIN = 3                   # paradas con una planta para darle su propia vuelta (lo mismo que pide el juego)
FIT = 1.15                      # la vuelta «casa» con la reaparición si no se va de ella más que esto
ZONE_PAD = 4                    # yardas que se deja de margen al rodear una zona prohibida
EDIT_NEAR = 2 * RADIUS          # yardas: una edición busca su grupo hasta esta distancia de donde se hizo


def _together(a, b, gap=SAME_PASS):
    """¿Hay alguna recogida de `a` y alguna de `b` en la misma pasada (las dos plantas estaban a la vez)?"""
    return any(abs(p["t"] - q["t"]) <= gap for p in a for q in b)


def _mid(m):
    return {"x": sum(p["x"] for p in m) / len(m), "y": sum(p["y"] for p in m) / len(m)}


def find_nodes(picks, w, h, radius=None):
    """Los nodos de unas recogidas propias: [{"ids": [plantas], "spots": [[recogidas de un punto]]}].
    1. Un nodo es de una planta. Cada punto (SPOT yardas) de cada planta es, de entrada, un nodo.
    2. Dos puntos de la misma planta recogidos en la misma pasada son dos nodos.
    3. Los que nunca coinciden, a menos de NODE yardas del primero (sin encadenar), son un nodo que cambia de punto,
       si entre todos suman UNION_PASSES pasadas; con menos, cada punto queda suelto.
    4. Dos nodos de plantas distintas que comparten un punto y nunca han dado a la vez son un nodo de varias plantas.
    Sin planta apuntada (id vacío) no se sabe si es la misma: cada punto es un nodo."""
    by_id = {}
    for p in picks:
        by_id.setdefault(p.get("id") or 0, []).append(p)
    out = []
    for nid, same in sorted(by_id.items()):
        left = sorted(cluster(same, w, h, SPOT), key=lambda m: (-len(m), _mid(m)["x"], _mid(m)["y"]))
        while left:
            node = [left.pop(0)]
            first = _mid(node[0])
            for s in sorted(left, key=lambda m: dist(first, _mid(m), w, h)) if nid else []:
                if dist(first, _mid(s), w, h) >= (radius or NODE):
                    break
                if not _together([p for m in node for p in m], s):
                    node.append(s)
            if len(node) > 1 and len(passes([p for m in node for p in m], SAME_PASS)) < UNION_PASSES:
                node = node[:1]
            for s in node[1:]:
                left.remove(s)
            out.append({"ids": [nid] if nid else [], "spots": node})
    again = True
    while again:            # regla 4: el mismo punto da varias plantas, nunca a la vez
        again = False
        for i, a in enumerate(out):
            for j in range(i + 1, len(out)):
                b = out[j]
                if not a["ids"] or not b["ids"] or set(a["ids"]) & set(b["ids"]):
                    continue
                if (any(dist(_mid(s), _mid(t), w, h) < SPOT for s in a["spots"] for t in b["spots"])
                        and not _together([p for m in a["spots"] for p in m], [p for m in b["spots"] for p in m])):
                    out[i] = {"ids": sorted(a["ids"] + b["ids"]), "spots": a["spots"] + b["spots"]}
                    del out[j]
                    again = True
                    break
            if again:
                break
    return out


def shape(own, w, h, nds=None, val=None):
    """De las recogidas propias de un grupo: {"type", "spots": [(x, y)], "n" plantas esperadas por pasada,
    "rad" yardas del centro al punto más lejano, "cx", "cy" centro de lo recogido, "nodes": sus nodos}.
    Tipo: c varios nodos (suelen verse varias plantas) · z un nodo que cambia de punto · f un nodo en un punto ·
    u una sola pasada, aún no se sabe. Cada nodo: {"ids", "pts", "own" recogidas, "passes", "value" cobre por planta}."""
    nds = nds or find_nodes(own, w, h)
    out = []
    for nd in nds:
        mem = [p for m in nd["spots"] for p in m]
        pts = sorted((round(_mid(m)["x"], 4), round(_mid(m)["y"], 4)) for m in nd["spots"])
        out.append({"ids": nd["ids"], "pts": pts, "own": len(mem), "passes": len(passes(mem, SAME_PASS)),
                    "ts": sorted(p["t"] for p in mem),
                    "value": (sum(pick_value(p, val) for p in mem) / len(mem)) if val else None})
    out.sort(key=lambda n: n["pts"])
    spots = sorted((_mid(m)["x"], _mid(m)["y"]) for nd in nds for m in nd["spots"])
    ps = passes(own)
    per = len(own) / len(ps)
    cx, cy = sum(p["x"] for p in own) / len(own), sum(p["y"] for p in own) / len(own)
    if len(nds) > 1:
        kind = "c"
    elif len(ps) < 2:
        kind = "u"
    elif len(spots) == 1:
        kind = "f"
    else:
        kind = "z"
    rad = max([RAD_MIN] + [math.hypot((x - cx) * w, (y - cy) * h) for x, y in spots])
    return {"type": kind, "spots": spots, "n": max(1, int(per + 0.5)), "rad": rad, "cx": cx, "cy": cy, "nodes": out}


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
    return (p.get("copper") or 0) + (p.get("bonus") or 0) + sum(q * (val(i) or 0) for i, q in p["items"].items())


def lotus_rate(picks):
    """Lotos de regalo por nodo de hierba alta: (frecuencia, lotos, nodos) con todas las recogidas propias
    ({mapa: [apuntes]}). Frecuencia 0 con menos de LOTUS_MIN nodos."""
    n = got = 0
    for ps in (picks or {}).values():
        for p in ps:
            if p["kind"] == "n" and p.get("id") in LOTUS_HERBS:
                n += 1
                got += sum(q for i, q in p["items"].items() if int(i) in ROAMING_ITEMS)
    return (got / n if n >= LOTUS_MIN else 0.0), got, n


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
            # los nodos se deciden con todas las recogidas del mapa (`find_nodes`); aquí llegan marcados en cada apunte
            by = {}
            for p in own:
                by.setdefault(p.get("nd"), {}).setdefault(p.get("sp"), []).append(p)
            nds = None
            if None not in by:
                nds = [{"ids": sorted({p["id"] for m in sp.values() for p in m if p.get("id")}), "spots": list(sp.values())}
                       for _, sp in sorted(by.items())]
            sh = shape(own, w, h, nds, val)
            g["shape"], g["spots"], g["n"], g["rad"], g["nodes"] = sh["type"], sh["spots"], sh["n"], sh["rad"], sh["nodes"]
            g["x"], g["y"] = round(sh["cx"], 4), round(sh["cy"], 4)      # el centro, donde tú has recogido
    return g


def _tour(d, first, fixed=False):
    """Vuelta cerrada por los puntos 0..n-1 con las distancias d[i][j]: vecino más cercano desde `first` y mejora
    por intercambio de tramos (2-opt). Devuelve los índices en orden."""
    n = len(d)
    if n < 3:
        return list(range(n))
    sym = all(abs(d[i][j] - d[j][i]) < 1e-6 for i in range(n) for j in range(i))
    total = lambda t: sum(d[a][b] for a, b in zip(t, t[1:] + t[:1]))
    left = set(range(n))
    cur = first
    tour = [cur]
    left.discard(cur)
    while left:
        cur = min(left, key=lambda j: (d[cur][j], j))
        tour.append(cur)
        left.discard(cur)
    better, guard = True, 0
    while better and guard < 60:
        better, guard = False, guard + 1
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                a, b, c, e = tour[i - 1], tour[i], tour[j], tour[(j + 1) % n]
                if not sym:
                    # con bajadas, dar la vuelta a un tramo cambia también lo de dentro: se mide la vuelta entera
                    new = tour[:i] + tour[i:j + 1][::-1] + tour[j + 1:]
                    if total(new) < total(tour) - 1e-9:
                        tour, better = new, True
                elif d[a][c] + d[b][e] < d[a][b] + d[c][e] - 1e-9:
                    tour[i:j + 1] = reversed(tour[i:j + 1])
                    better = True
        if not sym:
            # y cambiar una parada de puesto, que es lo que el intercambio de tramos no alcanza en un solo sentido
            for i in range(1, n):
                for j in range(1, n):
                    new = tour[:i] + tour[i + 1:]
                    new.insert(j, tour[i])
                    if total(new) < total(tour) - 1e-9:
                        tour, better = new, True
    if not sym and total(tour[:1] + tour[:0:-1]) < total(tour) - 1e-9:
        tour = tour[:1] + tour[:0:-1]       # la misma vuelta, en el otro sentido
    return tour


def order(groups, w, h):
    """Vuelta por todos los grupos: vecino más cercano desde el de más al norte y al oeste, y mejora por intercambio
    de tramos (2-opt). Devuelve los índices en orden."""
    n = len(groups)
    if n < 3:
        return list(range(n))
    d = [[dist(a, b, w, h) for b in groups] for a in groups]
    return _tour(d, min(range(n), key=lambda i: (groups[i]["y"], groups[i]["x"])))


# ----------------------------------------------------------------------
# Ediciones a mano (work/ruta_edits.json, las escribe el panel de escritorio): mandan sobre lo calculado.
#   {"ops": [...], "orden": [[x, y], ...], "zonas": [[[x, y], ...], ...], "bajadas": [[[x, y], ...], ...], "ajuste": bool}
# Una zona es un polígono por el que no se pasa. Una bajada es una línea que solo se cruza en un sentido (un cortado
# que se salta hacia abajo y no se sube): ver `_oneway`.
# Cada operación nombra sus grupos por el punto donde estaban al editarlos, no por su número: los grupos se rehacen
# con cada recogida y los números cambian. Se aplican por orden:
#   {"op": "unir", "pts": [[x, y], ...]}            esos grupos son una sola parada
#   {"op": "partir", "de": [x, y], "en": [[x, y], ...]}   ese grupo se reparte entre esos centros
#   {"op": "mover", "de": [x, y], "a": [x, y]}      la parada se marca en otro punto
#   {"op": "borrar", "de": [x, y]}                  ese grupo no entra en la ruta
#   {"op": "incluir", "de": [x, y]}                 un grupo solo de GatherMate2 que sí entra
# ----------------------------------------------------------------------
def _center(m):
    own = [p for p in m if "t" in p] or m
    return {"x": sum(p["x"] for p in own) / len(own), "y": sum(p["y"] for p in own) / len(own)}


def _pt(xy):
    return {"x": float(xy[0]), "y": float(xy[1])}


def merge_parts(parts, w, h, radius=MERGE):
    """Un sitio es una parada: junta los grupos de la misma profesión con recogidas propias cuyos centros están a
    menos de `radius`, sea cual sea la planta. parts: [{"prof", "m": [puntos], "pool"}]."""
    parts = [dict(p) for p in parts]
    again = True
    while again:
        again = False
        own = [i for i, p in enumerate(parts) if any("t" in q for q in p["m"])]
        for k, i in enumerate(own):
            for j in own[k + 1:]:
                if parts[i]["prof"] == parts[j]["prof"] and dist(_center(parts[i]["m"]), _center(parts[j]["m"]), w, h) < radius:
                    parts[i] = {"prof": parts[i]["prof"], "m": parts[i]["m"] + parts[j]["m"],
                                "pool": parts[i]["pool"] and parts[j]["pool"]}
                    del parts[j]
                    again = True
                    break
            if again:
                break
    return parts


def _nearest(items, center, xy, w, h, limit=EDIT_NEAR):
    """Índice del elemento cuyo centro (center(elemento) → {"x", "y"}) cae más cerca de xy, o None si ninguno está
    a menos de `limit` yardas."""
    p = _pt(xy)
    best = min(((dist(center(it), p, w, h), i) for i, it in enumerate(items)), default=None)
    return best[1] if best and best[0] <= limit else None


def edit_parts(parts, ops, w, h):
    """Aplica «unir» y «partir» a los grupos sin hacer. Devuelve (parts, [índices de las operaciones sin grupo])."""
    parts, stale = list(parts), []
    center = lambda p: _center(p["m"])
    for k, op in enumerate(ops or []):
        if op.get("op") == "unir":
            ids = []
            for xy in op.get("pts") or []:
                i = _nearest(parts, center, xy, w, h)
                if i is not None and i not in ids:
                    ids.append(i)
            if len(ids) < 2:
                stale.append(k)
                continue
            one = {"prof": parts[ids[0]]["prof"], "m": [q for i in ids for q in parts[i]["m"]], "pool": False}
            parts = [p for i, p in enumerate(parts) if i not in ids] + [one]
        elif op.get("op") == "partir":
            i = _nearest(parts, center, op.get("de") or [9, 9], w, h)
            cs = [_pt(c) for c in op.get("en") or []]
            if i is None or len(cs) < 2:
                stale.append(k)
                continue
            split = [[] for _ in cs]
            for q in parts[i]["m"]:
                split[min(range(len(cs)), key=lambda c: dist(cs[c], q, w, h))].append(q)
            split = [m for m in split if m]
            if len(split) < 2:
                stale.append(k)
                continue
            parts = parts[:i] + parts[i + 1:] + [{"prof": parts[i]["prof"], "m": m, "pool": False} for m in split]
    return parts, stale


def edit_groups(groups, ops, w, h):
    """Aplica «mover», «borrar» e «incluir» a los grupos ya hechos (por su centro de antes de moverlos: ox, oy).
    Devuelve los índices de las operaciones que no encontraron grupo."""
    stale = []
    center = lambda g: {"x": g["ox"], "y": g["oy"]}
    for k, op in enumerate(ops or []):
        kind = op.get("op")
        if kind not in ("mover", "borrar", "incluir"):
            continue
        i = _nearest(groups, center, op.get("de") or [9, 9], w, h, RADIUS)
        if i is None or (kind == "incluir" and groups[i]["src"] != "gm"):
            stale.append(k)
        elif kind == "mover":
            groups[i]["x"], groups[i]["y"] = round(float(op["a"][0]), 4), round(float(op["a"][1]), 4)
            groups[i]["moved"] = True
        elif kind == "borrar":
            groups[i]["off"] = True
        else:
            groups[i]["inc"] = True
    return stale


# ----------------------------------------------------------------------
# Zonas por las que no se pasa: polígonos dibujados a mano. La distancia entre dos paradas es el camino que los
# rodea, por sus esquinas.
# ----------------------------------------------------------------------
class _Poly(list):
    """Un polígono (lista de puntos en yardas) con su caja y sus lados ya preparados, para no rehacerlos en cada
    comprobación: el editor de mapas hace cientos de miles."""
    def __init__(self, pts):
        super().__init__(pts)
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        self.box = (min(xs), min(ys), max(xs), max(ys))
        # por lado: x1, y1, x2, y2 y su caja
        self.edges = [(c[0], c[1], e[0], e[1], min(c[0], e[0]), min(c[1], e[1]), max(c[0], e[0]), max(c[1], e[1]))
                      for c, e in zip(pts, pts[1:] + pts[:1])]


def _inside(p, poly):
    x, y, inside = p[0], p[1], False
    box = getattr(poly, "box", None)
    if box:
        if x < box[0] or x > box[2] or y < box[1] or y > box[3]:
            return False
        for x1, y1, x2, y2, _, lo, _, hi in poly.edges:
            if lo <= y <= hi and (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _orient(a, b, c):
    v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return (v > 1e-9) - (v < -1e-9)


def _blocked(a, b, polys):
    """¿Corta el tramo a-b alguno de los polígonos? (en yardas)"""
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    lox, hix = (ax, bx) if ax <= bx else (bx, ax)
    loy, hiy = (ay, by) if ay <= by else (by, ay)
    dx, dy = bx - ax, by - ay
    for poly in polys:
        if not isinstance(poly, _Poly):
            poly = _Poly(poly)
        box = poly.box
        if hix < box[0] or lox > box[2] or hiy < box[1] or loy > box[3]:
            continue                # ni se tocan: el tramo entero queda fuera de la caja del polígono
        for cx, cy, ex, ey, elx, ely, ehx, ehy in poly.edges:
            if ehx < lox or elx > hix or ehy < loy or ely > hiy:
                continue
            # las mismas cuentas que _orient, sin llamar: de qué lado del tramo cae cada punta del lado, y al revés
            v1 = dx * (cy - ay) - dy * (cx - ax)
            v2 = dx * (ey - ay) - dy * (ex - ax)
            if not ((v1 > 1e-9 and v2 < -1e-9) or (v1 < -1e-9 and v2 > 1e-9)):
                continue
            fx, fy = ex - cx, ey - cy
            v3 = fx * (ay - cy) - fy * (ax - cx)
            v4 = fx * (by - cy) - fy * (bx - cx)
            if (v3 > 1e-9 and v4 < -1e-9) or (v3 < -1e-9 and v4 > 1e-9):
                return True
        for f in (0.25, 0.5, 0.75):
            if _inside((ax + dx * f, ay + dy * f), poly):
                return True
    return False


def _oneway(a, b, walls):
    """¿Sube el tramo a-b por alguna bajada? Una bajada es una línea [c, e, ...]: andando de su primer punto al
    último, lo alto queda a un lado (el de `_orient` negativo) y solo se cruza de ahí hacia el otro."""
    for wall in walls:
        for c, e in zip(wall, wall[1:]):
            oa, ob = _orient(c, e, a), _orient(c, e, b)
            if oa > 0 and ob < 0 and _orient(a, b, c) * _orient(a, b, e) < 0:
                return True
    return False


def zone_graph(zonas, w, h, bajadas=None):
    """Lo que hace falta para rodear las zonas: {"polys": polígonos en yardas, "nodes": sus esquinas, apartadas
    ZONE_PAD yardas hacia fuera, "vis": qué esquinas se ven entre sí}. None si no hay zonas."""
    polys = [_Poly([(float(x) * w, float(y) * h) for x, y in z]) for z in (zonas or []) if len(z) >= 3]
    walls = [[(float(x) * w, float(y) * h) for x, y in z] for z in (bajadas or []) if len(z) >= 2]
    if not polys and not walls:
        return None
    nodes = []
    for wall in walls:
        # una bajada se rodea por sus extremos (un poco más allá de cada uno) y por fuera de sus codos
        for v, o in ((wall[0], wall[1]), (wall[-1], wall[-2])):
            l = math.hypot(v[0] - o[0], v[1] - o[1]) or 1
            nodes.append((v[0] + (v[0] - o[0]) / l * ZONE_PAD, v[1] + (v[1] - o[1]) / l * ZONE_PAD))
        for a, v, b in zip(wall, wall[1:], wall[2:]):
            ux, uy = v[0] - a[0], v[1] - a[1]
            vx, vy = v[0] - b[0], v[1] - b[1]
            lu, lv = math.hypot(ux, uy) or 1, math.hypot(vx, vy) or 1
            dx, dy = ux / lu + vx / lv, uy / lu + vy / lv
            ld = math.hypot(dx, dy)
            if ld > 1e-6:
                nodes.append((v[0] + dx / ld * ZONE_PAD, v[1] + dy / ld * ZONE_PAD))
    nodes = [q for q in nodes if not any(_inside(q, p) for p in polys)]
    for poly in polys:
        n = len(poly)
        for i, v in enumerate(poly):
            a, b = poly[i - 1], poly[(i + 1) % n]
            ux, uy = v[0] - a[0], v[1] - a[1]
            vx, vy = v[0] - b[0], v[1] - b[1]
            lu, lv = math.hypot(ux, uy) or 1, math.hypot(vx, vy) or 1
            dx, dy = ux / lu + vx / lv, uy / lu + vy / lv
            ld = math.hypot(dx, dy)
            if ld < 1e-6:
                continue
            q = (v[0] + dx / ld * ZONE_PAD, v[1] + dy / ld * ZONE_PAD)
            if not any(_inside(q, p) for p in polys):       # una esquina hacia dentro no sirve para rodear
                nodes.append(q)
    vis = [[i != j and not _blocked(a, b, polys) and not _oneway(a, b, walls) for j, b in enumerate(nodes)]
           for i, a in enumerate(nodes)]
    return {"polys": polys, "walls": walls, "nodes": nodes, "vis": vis, "w": w, "h": h}


def path(a, b, zg, w, h):
    """(yardas, [puntos intermedios x, y de 0 a 1]) de a a b ({"x", "y"}) rodeando las zonas y sin subir por las
    bajadas (por eso de a a b no tiene por qué medir lo mismo que de b a a). Sin zonas, o si no hay manera de
    rodearlas, la línea recta."""
    straight = dist(a, b, w, h)
    if not zg:
        return straight, []
    A, B = (a["x"] * w, a["y"] * h), (b["x"] * w, b["y"] * h)
    # una parada dentro de una zona: esa zona no cuenta para llegar a ella
    polys = [p for p in zg["polys"] if not _inside(A, p) and not _inside(B, p)]
    walls = zg["walls"]
    cut = lambda p, q: _blocked(p, q, polys) or _oneway(p, q, walls)
    if not cut(A, B):
        return straight, []
    nodes = zg["nodes"]
    n = len(nodes)
    same = len(polys) == len(zg["polys"])
    see = lambda i, j: zg["vis"][i][j] if same else not cut(nodes[i], nodes[j])
    hyp = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1])
    best = {i: hyp(A, nodes[i]) for i in range(n) if not cut(A, nodes[i])}
    prev, done = {i: None for i in best}, set()
    end, endprev = None, None
    while True:
        cand = [i for i in best if i not in done]
        if not cand:
            break
        i = min(cand, key=lambda i: best[i])
        if end is not None and best[i] >= end:
            break
        done.add(i)
        if not cut(nodes[i], B):
            total = best[i] + hyp(nodes[i], B)
            if end is None or total < end:
                end, endprev = total, i
        for j in range(n):
            if j not in done and see(i, j):
                dj = best[i] + hyp(nodes[i], nodes[j])
                if j not in best or dj < best[j]:
                    best[j], prev[j] = dj, i
    if end is None:
        return straight, []
    via, i = [], endprev
    while i is not None:
        via.append([round(nodes[i][0] / w, 4), round(nodes[i][1] / h, 4)])
        i = prev[i]
    return end, via[::-1]


REAL_NEAR = 40                  # yardas: un tramo medido con PathLab es de la parada que tenga más cerca que esto
REAL_CUT = 3.0                  # dos paradas medidas sin camino a pie entre ellas: la recta por esto


def read_paths(archive, market):
    """{mapa: [{"ax", "ay", "bx", "by", "yards", "pts"}]}: los tramos medidos en el juego con PathLab
    (RutaMedir.lua, tabla farm_paths); vacío si aún no hay tabla."""
    out = {}
    if not archive or not os.path.exists(archive):
        return out
    con = sqlite3.connect(archive)
    try:
        for m, ax, ay, bx, by, yd, pts in con.execute(
                "SELECT p.map, p.ax, p.ay, p.bx, p.by, p.yards, p.pts FROM farm_paths p "
                "JOIN markets k ON k.market_id = p.market_id WHERE k.key = ? ORDER BY p.t", (market,)):
            out.setdefault(m, []).append({"ax": ax, "ay": ay, "bx": bx, "by": by, "yards": yd, "pts": json.loads(pts or "[]")})
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return out


def real_graph(groups, ids, real, w, h, zg=None):
    """Los tramos medidos con PathLab, como grafo entre las paradas `ids`: {"edges": {i: {j: (yardas, puntos)}},
    "memo", "cut"} o None si ninguno casa con una parada. Un tramo medido en un solo sentido vale en los dos; medido
    en los dos, cada sentido lleva lo suyo (por un cortado se baja de un salto y se sube dando la vuelta). Una pareja
    medida sin camino (yardas < 0) deja a las dos paradas en el grafo, pero sin unir.
    `zg` (zone_graph): un tramo medido que pisa una zona prohibida no se usa ("cut" dice cuántos). PathLab sabe por
    dónde se puede andar, no por dónde quieres pasar tú: una cueva llena de bichos se cierra dibujándole una zona."""
    def near(x, y):
        best = None
        for i in ids:
            d = dist({"x": x, "y": y}, groups[i], w, h)
            if d <= REAL_NEAR and (best is None or d < best[0]):
                best = (d, i)
        return best[1] if best else None
    polys = zg["polys"] if zg else []
    def closed(p):
        line = [(q[0] * w, q[1] * h) for q in [(p["ax"], p["ay"])] + [tuple(q) for q in p.get("pts") or []] + [(p["bx"], p["by"])]]
        # una parada dentro de una zona: esa zona no cuenta para llegar a ella (lo mismo que en `path`)
        ps = [z for z in polys if not _inside(line[0], z) and not _inside(line[-1], z)]
        return bool(ps) and any(_blocked(c, e, ps) or any(_inside(e, z) for z in ps) for c, e in zip(line, line[1:]))
    edges, own, none, cut = {}, {}, set(), 0
    for p in real or []:
        a, b = near(p["ax"], p["ay"]), near(p["bx"], p["by"])
        if a is None or b is None or a == b:
            continue
        edges.setdefault(a, {}); edges.setdefault(b, {})
        if p["yards"] < 0:
            none.add((a, b))
            continue
        if polys and closed(p):
            none.add((a, b)); cut += 1
            continue
        if (a, b) not in own or p["yards"] < own[(a, b)][0]:
            own[(a, b)] = (float(p["yards"]), [[round(q[0], 4), round(q[1], 4)] for q in p.get("pts") or []])
    for (a, b), (yd, pts) in own.items():
        edges[a][b] = (yd, pts)
        if (b, a) not in own and (b, a) not in none:
            edges[b][a] = (yd, pts[::-1])
    return {"edges": edges, "memo": {}, "cut": cut} if edges else None


def real_leg(rg, groups, i, j):
    """El camino medido de la parada i a la j: (yardas, puntos intermedios), encadenando tramos medidos si no hay uno
    directo (pasa entonces por las paradas de en medio). None si alguna de las dos no está medida; False si las dos
    lo están y no hay manera de unirlas a pie."""
    E = rg["edges"]
    if i not in E or j not in E:
        return None
    if i not in rg["memo"]:
        best, prev, done = {i: 0.0}, {i: None}, set()
        while True:
            cand = [k for k in best if k not in done]
            if not cand:
                break
            k = min(cand, key=lambda k: best[k])
            done.add(k)
            for n, (yd, _) in E[k].items():
                if n not in done and (n not in best or best[k] + yd < best[n]):
                    best[n], prev[n] = best[k] + yd, k
        rg["memo"][i] = (best, prev)
    best, prev = rg["memo"][i]
    if j not in best:
        return False
    via, k = [], j
    while prev[k] is not None:
        p = prev[k]
        via = ([[round(groups[p]["x"], 4), round(groups[p]["y"], 4)]] if p != i else []) + E[p][k][1] + via
        k = p
    return best[j], via


def resp_mid(g):
    lo, hi = resp_range(g)
    return (lo + hi) / 2


def in_lap(g):
    """¿Es una parada de la vuelta? Los grupos de nodos con recogidas tuyas, o que has incluido a mano."""
    return (g["kind"] == "n" and not g.get("rare") and not g.get("off") and (g.get("value") or 0) > 0
            and (g["src"] != "gm" or g.get("inc")))


def laps(groups, w, h, edits=None, real=None):
    """La vuelta de un mapa, elegida por tiempo: {"seq": [grupos en orden], "nA": cuántos son del circuito
    principal, "yards", "secs", "resp" reaparición que se toma, "gph" cobre por hora que se espera, "via": {puesto:
    [puntos]} los tramos que rodean una zona, "base": lo mismo sin ajustar, "plan": {"kind": "corta" | "alterna" |
    None, "drop" | "add": grupos, "secs", "gph"}, "ajuste": si el plan está aplicado}.
    Con `ajuste`, una vuelta más larga que la reaparición se queda con sus mejores paradas, y una más corta se
    alterna con un segundo circuito de puntos conocidos sin comprobar (se marcan `inc`).
    `real`: tramos medidos con PathLab (read_paths). Entre paradas medidas, las yardas y los puntos del tramo son los
    del camino real a pie; "real" dice cuántos tramos de la vuelta lo son. Un tramo medido que pisa una zona
    dibujada a mano no se usa: se encadenan los demás, y si no hay manera, se rodea la zona como sin medir."""
    edits = edits or {}
    zg = zone_graph(edits.get("zonas"), w, h, edits.get("bajadas"))
    stops = [i for i, g in enumerate(groups) if in_lap(g)]
    cands = [i for i, g in enumerate(groups) if g["kind"] == "n" and g["src"] == "gm" and not g.get("rare")
             and not g.get("off") and not g.get("inc") and (g.get("value") or 0) > 0
             and g.get("prof") in {groups[s].get("prof") for s in stops}]
    memo = {}
    rg = real_graph(groups, stops + cands, real, w, h, zg) if real else None
    measured = set()
    def leg(i, j):
        if i == j:
            return 0.0, []
        if (i, j) not in memo and rg:
            rl = real_leg(rg, groups, i, j)
            if rl:
                memo[(i, j)] = rl
                measured.add((i, j))
            elif rl is False and not (zg and rg.get("cut")):
                memo[(i, j)] = (dist(groups[i], groups[j], w, h) * REAL_CUT, [])
        if (i, j) not in memo:           # sin medir, o medido solo por dentro de una zona tuya: se rodea la zona
            memo[(i, j)] = path(groups[i], groups[j], zg, w, h)
            if not (zg and zg["walls"]) and (j, i) not in memo:
                memo[(j, i)] = (memo[(i, j)][0], memo[(i, j)][1][::-1])
        return memo[(i, j)]
    D = lambda i, j: leg(i, j)[0]
    length = lambda seq: sum(D(a, b) for a, b in zip(seq, seq[1:] + seq[:1])) if len(seq) > 1 else 0.0
    secs = lambda seq: length(seq) / SPEED + HANDLE * len(seq)
    def gph(seq):
        t = secs(seq)
        return sum(groups[i]["value"] * groups[i].get("occ", 1.0) * min(1.0, t / resp_mid(groups[i])) for i in seq) / t * 3600 if t else 0.0
    def plants(seq):            # plantas que se esperan en una vuelta, con la ocupación medida (None si no la hay)
        t = secs(seq)
        if not any("occ_n" in groups[i] for i in seq):
            return None
        return round(sum(groups[i].get("occ_n", len(groups[i].get("nodes") or [1])) * min(1.0, t / resp_mid(groups[i])) for i in seq), 1)

    # el orden: el puesto a mano manda; lo demás entra donde menos desvía
    seq = []
    for xy in edits.get("orden") or []:
        k = _nearest([groups[i] for i in stops], lambda g: {"x": g["ox"], "y": g["oy"]}, xy, w, h, RADIUS)
        if k is not None and stops[k] not in seq:
            seq.append(stops[k])
    manual = len(seq)
    rest = [i for i in stops if i not in seq]
    if not seq and rest:
        d = [[D(a, b) for b in rest] for a in rest]
        first = min(range(len(rest)), key=lambda k: (groups[rest[k]]["x"] + groups[rest[k]]["y"], k))
        seq, rest = [rest[k] for k in _tour(d, first)], []
    def insert(seq, i, lo=0):
        if len(seq) < 2:
            return seq + [i], D(seq[0], i) * 2 if seq else 0.0
        best = min(range(lo, len(seq)), key=lambda k: D(seq[k], i) + D(i, seq[(k + 1) % len(seq)]) - D(seq[k], seq[(k + 1) % len(seq)]))
        add = D(seq[best], i) + D(i, seq[(best + 1) % len(seq)]) - D(seq[best], seq[(best + 1) % len(seq)])
        return seq[:best + 1] + [i] + seq[best + 1:], add
    for i in rest:
        seq = insert(seq, i)[0]

    def info(seq):
        return {"n": len(seq), "yards": int(round(length(seq))), "secs": int(round(secs(seq))), "gph": int(round(gph(seq))),
                "plants": plants(seq), "nodes": sum(len(groups[i].get("nodes") or [1]) for i in seq)}
    mids = sorted(resp_mid(groups[i]) for i in seq)
    resp = mids[len(mids) // 2] if mids else None
    base, plan, nA = info(seq), {"kind": None}, len(seq)
    out = list(seq)
    if resp and len(seq) > 3 and secs(seq) > resp * FIT:
        # demasiado larga: se van cayendo las paradas que menos dan por lo que cuestan, mientras suba lo que se gana
        cut, drop = list(seq), []
        while len(cut) > 3 and secs(cut) > resp:
            tries = [(gph(cut[:k] + cut[k + 1:]), k) for k in range(len(cut))]
            g, k = max(tries)
            if g <= gph(cut) * 1.01:
                break
            drop.append(cut[k])
            cut = cut[:k] + cut[k + 1:]
        if drop:
            plan = dict(info(cut), kind="corta", drop=drop)
            if edits.get("ajuste"):
                out, nA = cut, len(cut)
    elif resp and seq and secs(seq) * FIT < resp:
        # demasiado corta: un segundo circuito con los puntos conocidos más cercanos que más dan por lo que desvían
        two, add, pool = list(seq), [], sorted(cands, key=lambda c: min(D(c, s) for s in seq))[:40]
        lo = len(seq) - 1
        while pool and secs(two) < resp:
            best = None
            for c in pool:
                new, extra = insert(two, c, lo)
                rate = groups[c]["value"] / (extra / SPEED + HANDLE)
                if best is None or rate > best[0]:
                    best = (rate, c, new)
            pool.remove(best[1])
            two = best[2]
            add.append(best[1])
        plan = dict(info(two), kind="alterna", add=add, wait=int(round(resp - secs(seq))))
        if add and edits.get("ajuste"):
            out = two
            for c in add:
                groups[c]["inc"] = True
    r = dict(info(out), seq=out, nA=nA, manual=manual, resp=int(resp) if resp else None, base=base, plan=plan,
             ajuste=bool(edits.get("ajuste")), via={})
    for k, (a, b) in enumerate(zip(out, out[1:] + out[:1])):
        if len(out) > 1 and leg(a, b)[1]:
            r["via"][k] = leg(a, b)[1]
    r["real"] = sum(1 for a, b in zip(out, out[1:] + out[:1]) if (a, b) in measured) if len(out) > 1 else 0
    # La vuelta de una sola planta (/oro gp planta …): las paradas que la tienen, con su propio orden y sus rodeos.
    # Quitarle paradas a la vuelta entera deja rodeos; el orden se hace de nuevo con las mismas yardas (a pie, si
    # están medidas con PathLab).
    r["plant"] = {}
    count = {}
    for i in out:
        for it in set(groups[i].get("items") or []):
            count[it] = count.get(it, 0) + 1
    for it, k in sorted(count.items()):
        if PLANT_MIN <= k < len(out):
            st = [i for i in out if it in (groups[i].get("items") or [])]
            # las paradas que has quitado a mano de la vuelta de esta planta (pestaña Mapas): siguen en la entera
            off = []
            for xy in ((edits.get("plantas") or {}).get(str(it)) or {}).get("off") or []:
                j = _nearest([groups[i] for i in st], lambda g: {"x": g["ox"], "y": g["oy"]}, xy, w, h, RADIUS)
                if j is not None and st[j] not in off:
                    off.append(st[j])
            st = [i for i in st if i not in off]
            if len(st) < PLANT_MIN:
                st, off = st + off, []          # con menos no hay vuelta: lo quitado no se aplica
            t = [st[j] for j in _tour([[D(a, b) for b in st] for a in st], 0)]
            r["plant"][it] = {"seq": t, "off": off, "yards": int(round(length(t))), "secs": int(round(secs(t))),
                              "via": {j: leg(a, b)[1] for j, (a, b) in enumerate(zip(t, t[1:] + t[:1])) if leg(a, b)[1]}}
    r["sweep"], r["sweep_yards"], r["sweep_secs"] = sweep(groups, out, r["via"], zg, w, h)
    return r


def sweep(groups, seq, via, zg, w, h):
    """El barrido de una vuelta: ({grupo: (x, y)}, yardas, segundos). Para ver una parada no hace falta pasar por su
    centro: basta un punto desde el que toda ella quede dentro del alcance del rastreo. Cada parada se acerca a la
    línea que une la anterior con la siguiente tanto como deja su radio. No se toca la que tiene un rodeo (zona
    prohibida o bajada) a la entrada o a la salida, ni si el punto nuevo quedara detrás de una zona."""
    n, pts = len(seq), {}
    if n < 3:
        return pts, 0, 0
    for k, i in enumerate(seq):
        g, a, b = groups[i], groups[seq[k - 1]], groups[seq[(k + 1) % n]]
        room = SWEEP_REACH - SWEEP_MARGIN - (g.get("rad") or RAD_MIN)
        if room <= 0 or (k - 1) % n in via or k in via:
            continue
        # el punto de la línea anterior-siguiente más cercano al centro
        ax, ay, bx, by, gx, gy = a["x"] * w, a["y"] * h, b["x"] * w, b["y"] * h, g["x"] * w, g["y"] * h
        dx, dy = bx - ax, by - ay
        f = ((gx - ax) * dx + (gy - ay) * dy) / (dx * dx + dy * dy) if dx or dy else 0
        f = max(0.0, min(1.0, f))
        tx, ty = ax + dx * f - gx, ay + dy * f - gy
        far = math.hypot(tx, ty)
        if far < 5:
            continue
        m = min(1.0, room / far)
        p = {"x": (gx + tx * m) / w, "y": (gy + ty * m) / h}
        if zg and (path(a, p, zg, w, h)[1] or path(p, b, zg, w, h)[1] or path(g, p, zg, w, h)[1]):
            continue
        pts[i] = (round(p["x"], 4), round(p["y"], 4))
    at = lambda i: {"x": pts[i][0], "y": pts[i][1]} if i in pts else groups[i]
    yards = 0.0
    for k, (a, b) in enumerate(zip(seq, seq[1:] + seq[:1])):
        yards += path(groups[a], groups[b], zg, w, h)[0] if k in via else dist(at(a), at(b), w, h)
    return pts, int(round(yards)), int(round(yards / SPEED + HANDLE * n))


# ----------------------------------------------------------------------
# Lo observado en el juego (tabla farm_obs): no solo las recogidas, también lo que se ve vacío o con planta.
#   s: "h" hay algo · "v" vacío · "o" se la llevó otro · "a" ha salido     w: cómo se supo (m minimapa, p al pasar,
#   b botón, d deducido)     o = 1: durante una observación (/oro ruta observar)
# Con ello se descubren los nodos enlazados y se mide la reaparición.
# ----------------------------------------------------------------------
def edit_obs(obs, ops):
    """Lo observado, con lo corregido a mano en el editor (`obs` de las ediciones): {"op": "quitar", "t", "x", "y"}
    borra una lectura equivocada, {"op": "cambiar", …, "s"} le cambia lo que se vio (por ejemplo vacío → se la llevó
    otro) y {"op": "poner", "t", "x", "y", "s", "id"} añade una que faltó. Se guardan aparte porque el juego vuelve a
    mandar sus apuntes en cada exportación."""
    key = lambda o: (int(o["t"]), round(float(o["x"]), 4), round(float(o["y"]), 4))
    out = {}
    for o in obs or []:
        out.setdefault(key(o), []).append(dict(o))
    for op in ops or []:
        k = key(op)
        if op["op"] == "quitar":
            out.pop(k, None)
        elif op["op"] == "cambiar":
            for o in out.get(k) or []:
                o["s"], o["w"], o["man"] = op["s"], "b", 1
        elif op["op"] == "poner":
            out[k] = [{"t": k[0], "x": k[1], "y": k[2], "s": op["s"], "w": "b", "id": int(op.get("id") or 0), "o": 0, "man": 1}]
    return sorted((o for v in out.values() for o in v), key=lambda o: (o["t"], o["x"], o["y"]))


def learn_node(picks, w, h):
    """¿Hay que encoger el radio de nodo en este mapa? {"n", "state", "need", "node", "scores": {radio: [aguantan,
    desmentidas]}, "use"}. Con las primeras recogidas (70 %) se hacen los nodos con cada radio de NODE_TRY; con las
    últimas se mira cada unión: aguanta si sus dos puntos han vuelto a dar planta y nunca a la vez, y queda desmentida
    si la dieron en la misma pasada. El radio solo baja: se toma el mayor, sin pasar del de partida, con menos uniones
    desmentidas. Subirlo no se aprende de las recogidas, porque «nunca coinciden» sale también por casualidad y unir
    más siempre parece acertar más; los nodos que saltan lejos son cosa de los enlaces (`find_links`), que sí se
    comprueban con lo que se ve vacío."""
    ps = sorted((p for p in picks if p.get("id")), key=lambda p: p["t"])
    out = {"n": len(ps), "state": "medido" if len(ps) >= NODE_PICKS else "aprendiendo", "need": max(0, NODE_PICKS - len(ps)),
           "node": NODE, "use": False}
    if len(ps) < NODE_PICKS:
        return out
    cut = int(len(ps) * (1 - LEARN_TEST))
    train, test = ps[:cut], ps[cut:]
    scores = {}
    for rad in NODE_TRY:
        held = broke = 0
        for nd in find_nodes(train, w, h, rad):
            later = [[p for p in test if p["id"] in nd["ids"] and dist(_mid(s), p, w, h) <= SPOT] for s in nd["spots"]]
            for i, a in enumerate(later):
                for b in later[i + 1:]:
                    if a and b:
                        if _together(a, b):
                            broke += 1
                        else:
                            held += 1
        scores[rad] = [held, broke]
    small = [r for r in NODE_TRY if r <= NODE]
    best = max(small, key=lambda r: (-scores[r][1], r))
    out.update(scores=scores, node=best, use=best != NODE and scores[best][1] < scores[NODE][1])
    return out


def read_obs(archive, market):
    """{mapa: [{"t", "x", "y", "s", "w", "id", "o"}]} del archivo; vacío si aún no tiene la tabla."""
    out = {}
    if not archive or not os.path.exists(archive):
        return out
    con = sqlite3.connect(archive)
    try:
        for t, m, x, y, st, how, pid, o in con.execute(
                "SELECT p.t, p.map, p.x, p.y, p.s, p.w, p.id, p.o FROM farm_obs p "
                "JOIN markets k ON k.market_id = p.market_id WHERE k.key = ? ORDER BY p.t", (market,)):
            out.setdefault(m, []).append({"t": t, "x": x, "y": y, "s": st, "w": how, "id": pid or 0, "o": o or 0})
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return out


def timelines(groups, obs, w, h):
    """Lo que se sabe de cada nodo en el tiempo: {(grupo, nodo): [(t, "y" | "h" | "v" | "o")]} ordenado. "y" es una
    recogida tuya (había planta y deja de haberla), "h" hay algo, "v" vacío, "o" se la llevó otro. Cada observación
    va al nodo que tiene un punto a menos de SPOT yardas (el de su planta, si la observación la dice)."""
    out, where = {}, []
    for gi, g in enumerate(groups):
        for ki, nd in enumerate(g.get("nodes") or []):
            out[(gi, ki)] = [(t, "y") for t in nd.get("ts") or []]
            where += [((gi, ki), nd, {"x": x, "y": y}) for x, y in nd["pts"]]
    for o in obs or []:
        best = None
        for key, nd, p in where:
            d = dist(p, o, w, h)
            if d <= SPOT and (not o.get("id") or not nd["ids"] or o["id"] in nd["ids"]) and (best is None or d < best[0]):
                best = (d, key)
        if best:
            out[best[1]].append((o["t"], "h" if o["s"] in ("h", "a") else "o" if o["s"] == "o" else "v"))
    for v in out.values():
        v.sort()
    return out


def find_links(groups, tl, w, h, ops=None, laps=None, rare=None):
    """Nodos enlazados: [{"nodes": [(grupo, nodo)], "manual", "pairs": [{"a", "b", "n", "both", "p"}]}] y los pares
    candidatos con sus números (para enseñarlos). Dos nodos de la misma planta a menos de LINK yardas están enlazados
    si se han visto los dos en la misma vuelta LINK_LAPS veces, nunca con planta a la vez, y eso sería raro por
    casualidad (menos de LINK_P con lo que da cada uno por separado). Una sola vez con planta los dos los desenlaza.
    A mano: {"op": "enlazar", "pts": [...]} los enlaza sin esperar a los datos y {"op": "desenlazar", "pts"} lo impide."""
    keys = sorted(tl)
    node = lambda k: groups[k[0]]["nodes"][k[1]]
    def near(a, b):
        return min(dist({"x": p[0], "y": p[1]}, {"x": q[0], "y": q[1]}, w, h) for p in node(a)["pts"] for q in node(b)["pts"])
    def at(xy):
        best = min(((dist({"x": p[0], "y": p[1]}, _pt(xy), w, h), k) for k in keys for p in node(k)["pts"]), default=None)
        return best[1] if best and best[0] <= EDIT_NEAR else None
    has = lambda v: v in ("y", "h")
    forced, banned = [], set()
    for op in ops or []:
        ks = [k for k in (at(xy) for xy in op.get("pts") or []) if k is not None]
        if op.get("op") == "enlazar" and len(set(ks)) > 1:
            forced.append(sorted(set(ks)))
        elif op.get("op") == "desenlazar":
            banned |= {(a, b) for a in ks for b in ks if a != b}
    cands, parent = [], {k: k for k in keys}
    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            ia, ib = node(a)["ids"], node(b)["ids"]
            if not ia or not ib or not set(ia) & set(ib) or near(a, b) > LINK or not tl[a] or not tl[b]:
                continue
            n = both = pa = pb = 0
            j = 0
            for t, va in tl[a]:
                while j + 1 < len(tl[b]) and abs(tl[b][j + 1][0] - t) <= abs(tl[b][j][0] - t):
                    j += 1
                tb, vb = tl[b][j]
                if abs(tb - t) > LINK_GAP:
                    continue
                n += 1
                pa += has(va)
                pb += has(vb)
                both += has(va) and has(vb)
            if not n:
                continue
            p = (1 - (pa / n) * (pb / n)) ** n          # lo probable que es no coincidir nunca, si fueran sueltos
            c = {"a": a, "b": b, "n": n, "both": both, "p": round(p, 4),
                 "linked": n >= (laps or LINK_LAPS) and both == 0 and p < (rare or LINK_P) and (a, b) not in banned}
            cands.append(c)
            if c["linked"]:
                parent[find(a)] = find(b)
    for ks in forced:
        for k in ks[1:]:
            parent[find(k)] = find(ks[0])
    sets = {}
    for k in keys:
        sets.setdefault(find(k), []).append(k)
    links = []
    for ks in sets.values():
        if len(ks) > 1:
            links.append({"nodes": ks, "manual": any(set(ks) >= set(f) for f in forced),
                          "pairs": [c for c in cands if c["a"] in ks and c["b"] in ks]})
    return links, cands


def learn_resp(groups, tl, links=None):
    """La reaparición de un mapa, de lo observado: {"n", "state": "aprendiendo" | "medido", "need", "lo", "hi",
    "score", "score_def", "use"}. Cada muestra es una observación de un nodo cuya última planta se sabe cuándo se
    fue (la recogiste tú o se la llevó otro): cuánto había pasado y si había planta. Un grupo enlazado es un solo
    nodo: la cuenta va de la recogida a la siguiente aparición en cualquiera de sus puntos. Lo aprendido solo se usa
    (`use`) si, comprobado con las últimas observaciones, acierta más que la horquilla supuesta."""
    owner = {}
    for n, l in enumerate(links or []):
        for k in l["nodes"]:
            owner[k] = "L%d" % n
    merged = {}
    for k, v in tl.items():
        if groups[k[0]].get("kind") == "n" and not groups[k[0]].get("rare"):
            merged.setdefault(owner.get(k, k), []).extend(v)
    samples = []                # (hora, segundos desde que se fue la planta, había planta)
    for v in merged.values():
        gone = None
        for t, what in sorted(v):
            if gone is not None and what in ("h", "v") and t > gone:
                samples.append((t, t - gone, what == "h"))
            if what in ("y", "o"):
                gone = t
            elif what == "h":
                gone = None     # hay planta: la cuenta vuelve a empezar cuando se vaya
    samples.sort()
    n = len(samples)
    out = {"n": n, "state": "medido" if n >= LEARN_MIN else "aprendiendo", "need": max(0, LEARN_MIN - n), "use": False}
    lo0, hi0 = RESPAWN_RANGE["n"]
    def prob(e, lo, hi):
        return 1.0 if e >= hi else 0.0 if e <= lo else (e - lo) / (hi - lo)
    def brier(ss, lo, hi):
        return sum((prob(e, lo, hi) - (1.0 if ok else 0.0)) ** 2 for _, e, ok in ss) / len(ss) if ss else None
    def fit(ss):
        yes, no = sorted(e for _, e, ok in ss if ok), sorted(e for _, e, ok in ss if not ok)
        if len(yes) < 2 or not no:
            return None
        hi = max(yes[1], RESPAWN_MIN)                   # la segunda aparición más temprana: una sola puede ser un error
        below = [e for e in no if e < hi]
        lo = below[-2] if len(below) > 1 else below[0] if below else 0
        return min(lo, hi * 0.9), min(hi, RESPAWN_MAX)
    if n < LEARN_MIN:
        return out
    cut = int(n * (1 - LEARN_TEST))
    got = fit(samples[:cut])
    if not got:
        return out
    test = samples[cut:]
    out.update(lo=int(got[0]), hi=int(got[1]), score=round(brier(test, *got), 4), score_def=round(brier(test, lo0, hi0), 4))
    out["use"] = out["score"] < out["score_def"]
    return out


OCC_FLAT = 600                  # s desde que se fue la planta: pasado esto, si iba a volver a ese sitio ya ha vuelto
OCC_MIN = 40                    # observaciones así de tardías para dar la ocupación de un mapa por medida
OCC_K = 8                       # pasadas «de más» con la media del mapa: un nodo con pocas tira hacia ella
OCC_STEP = 60                   # s: ancho de los tramos con que se busca cuánto tarda en volver
OCC_BAND = 3                    # horas de cada franja del día en que se parte la ocupación
OCC_BIN = 15                    # observaciones tempranas mínimas para ajustar la subida


def learn_occ(groups, tl, links=None):
    """La ocupación de un mapa: de las veces que un nodo ya debería tener planta, cuántas la tiene. En Forever las
    plantas saltan entre sitios (hay menos plantas vivas que sitios donde pueden salir), así que pasada la reaparición
    un sitio no está lleno seguro: lo está `occ` de las veces.
    {"n" observaciones tardías, "state": "aprendiendo" | "medido", "need", "occ" del mapa, "lo", "hi" (la horquilla en
    que la probabilidad sube de 0 a occ), "score", "score_def" (lo que falla con y sin ocupación; menos es mejor),
    "use", "nodes": {(grupo, nodo): occ}, "alive": [{"id" objeto del juego, "nodes" sitios, "alive" plantas vivas a
    la vez}]}. Un grupo enlazado es un solo nodo y su ocupación se reparte entre sus sitios."""
    owner, size = {}, {}
    for n, l in enumerate(links or []):
        for k in l["nodes"]:
            owner[k] = "L%d" % n
        size["L%d" % n] = len(l["nodes"])
    merged = {}
    for k, v in tl.items():
        if groups[k[0]].get("kind") == "n" and not groups[k[0]].get("rare"):
            merged.setdefault(owner.get(k, k), []).extend(v)
    samples = []                # (hora, segundos desde que se fue la planta, había planta, nodo)
    for key, v in merged.items():
        gone = None
        for t, what in sorted(v):
            if gone is not None and what in ("h", "v", "y") and t > gone:
                samples.append((t, t - gone, what != "v", key))
            if what in ("y", "o"):
                gone = t
            elif what == "h":
                gone = None     # hay planta: la cuenta vuelve a empezar cuando se vaya
    samples.sort(key=lambda x: x[:2])       # las claves mezclan nodos sueltos y enlaces: no se comparan
    late = [s for s in samples if s[1] >= OCC_FLAT]
    out = {"n": len(late), "state": "medido" if len(late) >= OCC_MIN else "aprendiendo", "need": max(0, OCC_MIN - len(late)),
           "use": False, "nodes": {}, "alive": []}
    if len(late) < OCC_MIN:
        return out
    lo0, hi0 = RESPAWN_RANGE["n"]
    def ramp(e, lo, hi):
        return 1.0 if e >= hi else 0.0 if e <= lo else (e - lo) / (hi - lo)
    def fit(ss):
        tail = [ok for _, e, ok, _ in ss if e >= OCC_FLAT]
        if len(tail) < OCC_MIN // 2:
            return None
        occ = sum(tail) / len(tail)
        if occ <= 0:
            return None
        # la subida: la horquilla (lo, hi), de tramo en tramo, con la que occ × rampa falla menos en lo observado antes
        # de OCC_FLAT. Mirar tramo a tramo engaña: en cada uno hay pocas observaciones.
        early = [(e, ok) for _, e, ok, _ in ss if e < OCC_FLAT]
        best = None
        for lo in range(OCC_STEP, OCC_FLAT - OCC_STEP + 1, OCC_STEP):
            for hi in range(max(lo + OCC_STEP, RESPAWN_MIN + OCC_STEP), OCC_FLAT + 1, OCC_STEP):
                err = sum((occ * ramp(e, lo, hi) - (1.0 if ok else 0.0)) ** 2 for e, ok in early)
                if best is None or err < best[0] - 1e-9:
                    best = (err, lo, hi)
        lo, hi = (best[1], best[2]) if best and len(early) >= OCC_BIN else (RESPAWN_MIN, OCC_FLAT)
        return occ, lo, hi
    brier = lambda ss, f: sum((f(e) - (1.0 if ok else 0.0)) ** 2 for _, e, ok, _ in ss) / len(ss) if ss else None
    cut = int(len(samples) * (1 - LEARN_TEST))
    got = fit(samples[:cut])
    if not got:
        return out
    test = samples[cut:]
    occ, lo, hi = fit(samples) or got
    out.update(occ=round(occ, 3), lo=int(lo), hi=int(hi), score=round(brier(test, lambda e: got[0] * ramp(e, got[1], got[2])), 4),
               score_def=round(brier(test, lambda e: ramp(e, lo0, hi0)), 4))
    out["use"] = out["score"] < out["score_def"]
    # por franja del día (de 3 en 3 horas, hora local): la ocupación depende sobre todo de cuánta gente hay
    bands = {}
    for t, e, ok, _ in late:
        b = time.localtime(t).tm_hour // OCC_BAND * OCC_BAND
        c = bands.setdefault(b, [0, 0])
        c[0] += 1
        c[1] += ok
    out["hours"] = [{"h": b, "n": c[0], "occ": round(c[1] / c[0], 3)} for b, c in sorted(bands.items()) if c[0] >= OCC_MIN]
    # cada nodo: lo suyo, tirando hacia la media del mapa cuando tiene pocas pasadas
    per = {}
    for _, e, ok, key in samples:
        if e >= hi:
            c = per.setdefault(key, [0, 0])
            c[0] += 1
            c[1] += ok
    alive = {}
    for key in merged:
        n, h = per.get(key, (0, 0))
        o = (h + occ * OCC_K) / (n + OCC_K)
        members = [k for k in tl if owner.get(k, k) == key and k in tl]
        for k in members:
            out["nodes"][k] = round(o / (size.get(key) or 1), 3)
        ids = groups[members[0][0]]["nodes"][members[0][1]].get("ids") or [0]
        a = alive.setdefault(ids[0], {"id": ids[0], "nodes": 0, "alive": 0.0})
        a["nodes"] += len(members)
        a["alive"] += o
    out["alive"] = sorted(({"id": a["id"], "nodes": a["nodes"], "alive": round(a["alive"], 1)} for a in alive.values()),
                          key=lambda a: -a["alive"])
    return out


def build_map(mapid, gm_points, picks, sizes, val, rate_gph=None, node_items=None, default_prof="herb", lotus=0.0,
              edits=None, obs=None, real=None):
    """La ruta de un mapa: {"w", "h", "sized", "groups": [...], "order": [...], "links", "params"}.
    gm_points: [(x, y, tipo)] de GatherMate2; picks: apuntes de ese mapa ({t, x, y, kind, id, copper, items});
    node_items(tipo) → {objeto: cantidad} por nodo de ese tipo, o None si no se sabe."""
    w, h, sized = size(mapid, sizes)
    def roam_pick(p):       # el nodo de loto; sin tipo de nodo apuntado, lo que solo dio loto
        if p["kind"] != "n":
            return False
        return p.get("id") in ROAMING_NODES or (not p.get("id") and bool(ROAMING_ITEMS & {int(i) for i in p["items"]}))
    roam = [dict(p, prof=default_prof) for p in picks if roam_pick(p)]
    picks = [p for p in picks if not roam_pick(p)]
    # el loto de regalo de una hierba no cuenta donde salió: cada nodo de hierba alta lleva su parte (lotus, en cobre)
    bonus = (val(sorted(ROAMING_ITEMS)[0]) or 0) * lotus
    def fair(p):
        if p["kind"] != "n":
            return p
        q = dict(p, items={i: n for i, n in p["items"].items() if int(i) not in ROAMING_ITEMS})
        if p.get("id") in LOTUS_HERBS and bonus:
            q["bonus"] = bonus
        return q
    picks = [fair(p) for p in picks]

    def roams(t):
        return bool(ROAMING_ITEMS & {int(i) for i in ((node_items(t) if node_items else None) or {})})
    # gm_points: lista (una sola profesión) o {profesión: lista}. Hierbas y minerales van en grupos aparte: no todos
    # los personajes recogen las dos cosas. Un apunte propio es de la profesión del nodo conocido más cercano.
    by_prof = gm_points if isinstance(gm_points, dict) else {default_prof: gm_points or []}
    roam += [{"x": x, "y": y, "type": t, "prof": prof} for prof, pts in by_prof.items() for x, y, t in pts if roams(t)]
    nodes = {prof: [{"x": x, "y": y, "type": t} for x, y, t in pts if not roams(t)] for prof, pts in by_prof.items()}
    mine, nodes_by = {}, {}     # recogidas propias por profesión, y sus nodos
    edits = edits or {}
    fixed = edits.get("params") or {}       # lo fijado a mano manda; después lo aprendido, si mejora; si no, lo de partida
    obs = edit_obs(obs, edits.get("obs"))
    for p in picks:
        if p["kind"] != "n":
            continue
        near = min(((dist(p, q, w, h), prof) for prof, pts in nodes.items() for q in pts if "t" not in q), default=None)
        mine.setdefault(near[1] if near and near[0] <= 2 * RADIUS else default_prof, []).append(p)
    # Los nodos se deciden con todas las recogidas de la profesión en el mapa (reglas de `find_nodes`) y cada uno va
    # entero a una parada: lo que se agrupa por cercanía es el centro del nodo, no cada recogida.
    k = 0
    lnode = learn_node([p for ps in mine.values() for p in ps], w, h)
    node_rad = fixed.get("node") or (lnode["node"] if lnode["use"] else NODE)
    for prof, ps in sorted(mine.items()):
        for nd in find_nodes(ps, w, h, node_rad):
            k += 1
            mem = []
            for j, m in enumerate(nd["spots"]):
                for p in m:
                    p["nd"], p["sp"] = k, j
                mem += m
            c = _mid(mem)
            nodes_by.setdefault(prof, []).append({"x": c["x"], "y": c["y"], "node": mem})
    keep = worth_npcs(picks, val, rate_gph)
    mobs = [p for p in picks if p["kind"] == "k" and p["id"] in keep]
    edits = edits or {}
    parts = []
    for prof in sorted(set(nodes) | set(nodes_by)):
        # una parada es lo que se ve a la vez: los puntos conocidos y tus nodos a STOP yardas del centro
        for m in cluster((nodes.get(prof) or []) + (nodes_by.get(prof) or []), w, h, fixed.get("stop") or STOP):
            parts.append({"prof": prof, "m": [q for p in m for q in (p["node"] if "node" in p else [p])], "pool": False})
    # un sitio es una parada: los grupos tuyos que se pisan se juntan, sea cual sea la planta; después, lo editado
    # a mano
    parts, stale = edit_parts(merge_parts(parts, w, h), edits.get("ops"), w, h)
    groups = []
    for part in parts:
        g = _group("n", part["m"], w, h, val, node_items, part["prof"])
        g["mem"] = [(round(p["x"], 4), round(p["y"], 4), p.get("id") or 0) for p in part["m"] if "t" in p]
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
    for kind, prof in [("n", prof) for prof in sorted(set(nodes) | set(nodes_by))] + [("k", None)]:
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
    for g in groups:
        g["ox"], g["oy"] = g["x"], g["y"]
    stale = sorted(set(stale) | set(edit_groups(groups, edits.get("ops"), w, h)))
    # lo observado: nodos enlazados (un contador para todos) y la reaparición medida, si acierta más que la supuesta
    tl = timelines(groups, obs, w, h)
    links, cands = find_links(groups, tl, w, h, edits.get("ops"), fixed.get("link_laps"), fixed.get("link_p"))
    for n, l in enumerate(links):
        for gi, ki in l["nodes"]:
            groups[gi]["nodes"][ki]["lk"] = n + 1
    params = learn_resp(groups, tl, links)
    # la tabla de parámetros del mapa: lo que vale cada uno y de dónde sale (a mano, aprendido o de partida)
    params["node"] = {"value": node_rad, "from": "mano" if fixed.get("node") else "aprendido" if lnode["use"] else "partida",
                      "learn": lnode}
    params["rules"] = {"stop": fixed.get("stop") or STOP, "link_laps": fixed.get("link_laps") or LINK_LAPS,
                       "link_p": fixed.get("link_p") or LINK_P, "fixed": sorted(fixed)}
    if params.get("use"):
        for g in groups:
            if g["kind"] == "n" and not g.get("rare"):      # vale más que el hueco entre pasadas de cada grupo
                g["respawn"], g["resp_lo"], g["respawn_own"] = params["hi"], params["lo"], True
    # la ocupación: cuántas veces tiene planta un nodo cuando ya le tocaba. Si acierta más que suponerlo siempre lleno,
    # cada nodo lleva la suya y la horquilla de reaparición pasa a ser la de la subida medida.
    occ = learn_occ(groups, tl, links)
    params["occ"] = {k: v for k, v in occ.items() if k != "nodes"}
    if occ["use"]:
        for (gi, ki), o in occ["nodes"].items():
            groups[gi]["nodes"][ki]["occ"] = o
        for g in groups:
            if g["kind"] == "n" and not g.get("rare") and g.get("nodes"):
                os_ = [(n.get("occ", occ["occ"]), n.get("value") or 1.0) for n in g["nodes"]]
                g["occ"] = round(sum(o * v for o, v in os_) / sum(v for _, v in os_), 3)
                g["occ_n"] = round(sum(o for o, _ in os_), 3)       # plantas que suele haber en la parada
                g["respawn"], g["resp_lo"], g["respawn_own"] = occ["hi"], occ["lo"], True
    lap = laps(groups, w, h, edits, real)
    return {"w": w, "h": h, "sized": sized, "groups": groups, "order": order(groups, w, h), "lap": lap, "stale": stale,
            "links": links, "link_cands": cands, "params": params}


GATHER_X = 2                    # Forever dobla lo que dan las plantas y hasta el 26/12 el juego apuntaba la mitad


def qfix(con):
    """{"t", "slot", "bag"}: desde cuándo el juego cuenta bien lo recogido de los nodos y cuántas unidades añadieron la
    ventana de botín y las bolsas; None si aún no ha llegado ninguna exportación con el arreglo (entonces no se corrige
    nada: no se sabe dónde acaba lo viejo). Lo recogido de nodos antes de "t" se multiplica por GATHER_X al leerlo."""
    try:
        row = con.execute("SELECT value FROM meta WHERE key = 'farm_qfix'").fetchone()
    except sqlite3.OperationalError:
        return None
    return json.loads(row[0]) if row else None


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
        cut = (qfix(con) or {}).get("t") or 0
        for t, m, x, y, kind, pid, copper, items in con.execute(
                "SELECT p.t, p.map, p.x, p.y, p.kind, p.id, p.copper, p.items FROM farm_picks p "
                "JOIN markets k ON k.market_id = p.market_id WHERE k.key = ? ORDER BY p.t", (market,)):
            x2 = GATHER_X if kind == "n" and t < cut else 1
            picks.setdefault(m, []).append({"t": t, "x": x, "y": y, "kind": kind, "id": pid, "copper": copper or 0,
                                            "items": {int(i): q * x2 for i, q in json.loads(items or "{}").items()}})
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return picks, sizes


def build(points, picks, sizes, val, rate_gph=None, node_items=None, kinds=("herb", "mine"), maps=None, edits=None,
          obs=None, real=None):
    """{mapa: ruta} para los mapas con nodos de GatherMate2 de las profesiones `kinds` o con apuntes propios.
    points: gathermate.load_points; `maps` limita los mapas (None: todos); edits: {"mapa": ediciones a mano}."""
    gm = {}
    for kind in kinds:
        for m, pts in ((points or {}).get(kind) or {}).items():
            gm.setdefault(m, {})[kind] = pts
    out = {}
    lotus = lotus_rate(picks)[0]
    for m in sorted(set(gm) | set(picks or {})):
        if maps is not None and m not in maps:
            continue
        r = build_map(m, gm.get(m) or {}, (picks or {}).get(m) or [], sizes, val, rate_gph, node_items,
                      kinds[0] if kinds else "herb", lotus, (edits or {}).get(str(m)), (obs or {}).get(m),
                      (real or {}).get(m))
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
    if g.get("resp_lo") is not None:        # aprendida de lo observado: su propia horquilla
        return int(g["resp_lo"]), r
    if g.get("respawn_own"):
        return int(r * MEASURED_LO), r
    if g.get("rare") or g["kind"] not in RESPAWN_RANGE:
        return int(r * MEASURED_LO), r
    return RESPAWN_RANGE[g["kind"]]


def lua_lines(ruta):
    """Las líneas del bloque `ruta` de Farmeo.lua. Por grupo: x, y, k (n nodo, k criatura), v cobre por pasada,
    r segundos de reaparición, s = 1 si el tiempo es supuesto, o origen (gm, own, both), p profesión (herb, mine; las
    criaturas no llevan), it objetos principales; off = 1 quitado a mano, inc = 1 de GatherMate2 pero incluido. Por
    mapa, `lap` es la vuelta en orden (la calcula `laps`, con lo editado y las zonas), `la` cuántas de sus paradas
    son del circuito principal y `via` los rodeos de los tramos que no van en línea recta."""
    lines = ["ruta = {"]
    for m, r in sorted(ruta.items()):
        lap = r.get("lap")
        via = ""
        # los rodeos, por tramo: ["de:a"] = puntos intermedios (para pintarlos y contar sus yardas en el juego);
        # los de la vuelta entera y los de la vuelta de cada planta (`pl`: { [objeto] = paradas en orden })
        parts, pl = {}, []
        for tour in ([lap] if lap else []) + [t for _, t in sorted(((lap or {}).get("plant") or {}).items())]:
            seq = tour["seq"]
            for k, pts in sorted((tour.get("via") or {}).items()):
                a, b = seq[int(k)], seq[(int(k) + 1) % len(seq)]
                if "%d:%d" % (b + 1, a + 1) not in parts:       # el tramo al revés vale con los mismos puntos
                    parts["%d:%d" % (a + 1, b + 1)] = ",".join("{%.4f,%.4f}" % (q[0], q[1]) for q in pts)
        if parts:
            via = "via = {%s}, " % ",".join('["%s"]={%s}' % kv for kv in parts.items())
        for it, t in sorted(((lap or {}).get("plant") or {}).items()):
            pl.append("[%d]={%s}" % (it, ",".join(str(i + 1) for i in t["seq"])))
        if pl:
            via += "pl = {%s}, " % ",".join(pl)
        sw = (lap or {}).get("sweep") or {}
        if lap and lap.get("sweep_secs"):
            via += "ls = %d, sr = %d, " % (lap["sweep_secs"], SWEEP_REACH)
        lap = f'lap = {{{",".join(str(i + 1) for i in lap["seq"])}}}, la = {lap["nA"]}, {via}' if lap else ""
        lines.append(f'[{m}] = {{ w = {int(r["w"])}, h = {int(r["h"])}, sized = {"true" if r["sized"] else "false"}, '
                     f'ord = {{{",".join(str(i + 1) for i in r["order"])}}}, {lap}g = {{')
        for gi, g in enumerate(r["groups"]):
            prof = 'p="%s",' % g["prof"] if g.get("prof") else ""
            if gi in sw:            # punto de barrido: desde él se ve la parada entera sin llegar al centro
                prof += "bx=%.4f,by=%.4f," % sw[gi]
            if g.get("rare"):
                prof += "rare=1,"
            if g.get("off"):
                prof += "off=1,"
            if g.get("inc"):
                prof += "inc=1,"
            if g.get("shape"):
                prof += 't="%s",n=%d,rad=%d,pts={%s},' % (g["shape"], g["n"], int(round(g["rad"])),
                                                         ",".join("{%.4f,%.4f}" % s for s in g["spots"]))
                if len(g.get("nodes") or []) > 1 or any(len(n["ids"]) > 1 or n.get("lk") for n in g.get("nodes") or []):
                    # nd: los nodos de la parada (v cobre por planta, id plantas, pts sus puntos, lk enlace)
                    prof += "nd={%s}," % ",".join(
                        "{v=%d,id={%s},pts={%s}%s%s}" % (int(round(n["value"] or 0)), ",".join(str(i) for i in n["ids"]),
                                                        ",".join("{%.4f,%.4f}" % q for q in n["pts"]),
                                                        ",lk=%d" % n["lk"] if n.get("lk") else "",
                                                        ",oc=%.2f" % n["occ"] if n.get("occ") is not None else "") for n in g["nodes"])
            if g.get("occ") is not None:        # oc: de las veces que ya tocaba, cuántas tiene planta (las plantas saltan)
                prof += "oc=%.2f," % g["occ"]
            lo, hi = resp_range(g)
            prof += "r0=%d," % lo
            lines.append(f'{{x={g["x"]:.4f},y={g["y"]:.4f},k="{g["kind"]}",v={int(round(g["value"]))},r={hi},'
                         f's={0 if g["respawn_own"] else 1},o="{g["src"]}",{prof}it={{{",".join(str(i) for i in g["items"])}}}}},')
        lines.append("} },")
    lines.append("},")
    return lines


# ----------------------------------------------------------------------
# Lo que el panel necesita para rehacer la ruta sin AzerothCore: la base (la deja el plan) y las ediciones
# ----------------------------------------------------------------------
BASE_FILE, EDITS_FILE = "ruta_base.json", "ruta_edits.json"
OPS = {"unir": ("pts",), "partir": ("de", "en"), "mover": ("de", "a"), "borrar": ("de",), "incluir": ("de",),
       "enlazar": ("pts",), "desenlazar": ("pts",)}


def load_edits(work_dir):
    """{"mapa": ediciones} de work/ruta_edits.json; vacío si no existe o está roto."""
    try:
        with open(os.path.join(work_dir, EDITS_FILE), encoding="utf-8") as fh:
            e = json.load(fh)
        return e if isinstance(e, dict) else {}
    except (OSError, ValueError):
        return {}


def clean_edits(e):
    """Las ediciones de un mapa, saneadas: solo lo que se entiende, con las coordenadas de 0 a 1."""
    def xy(v):
        x, y = float(v[0]), float(v[1])
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("fuera del mapa")
        return [round(x, 4), round(y, 4)]
    out = {"ops": [], "orden": [], "zonas": [], "bajadas": [], "ajuste": bool((e or {}).get("ajuste"))}
    for op in (e or {}).get("ops") or []:
        try:
            fields = OPS[op["op"]]
            o = {"op": op["op"]}
            for f in fields:
                o[f] = [xy(v) for v in op[f]] if f in ("pts", "en") else xy(op[f])
            if (o["op"] == "unir" and len(o["pts"]) < 2) or (o["op"] == "partir" and len(o["en"]) < 2):
                continue
            out["ops"].append(o)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    try:
        out["orden"] = [xy(v) for v in (e or {}).get("orden") or []]
    except (TypeError, ValueError, IndexError):
        pass
    for z in (e or {}).get("zonas") or []:
        try:
            z = [xy(v) for v in z]
            if len(z) >= 3:
                out["zonas"].append(z)
        except (TypeError, ValueError, IndexError):
            continue
    for z in (e or {}).get("bajadas") or []:
        try:
            z = [xy(v) for v in z]
            if len(z) >= 2:
                out["bajadas"].append(z)
        except (TypeError, ValueError, IndexError):
            continue
    obs = []
    for op in (e or {}).get("obs") or []:       # correcciones a lo observado (ver `edit_obs`)
        try:
            x, y = xy([op["x"], op["y"]])
            o = {"op": op["op"], "t": int(op["t"]), "x": x, "y": y}
            if o["op"] not in ("quitar", "cambiar", "poner") or o["t"] <= 0:
                continue
            if o["op"] != "quitar":
                if op["s"] not in OBS_STATES:
                    continue
                o["s"] = op["s"]
            if o["op"] == "poner":
                o["id"] = int(op.get("id") or 0)
            obs.append(o)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    if obs:
        out["obs"] = obs
    params = {}
    for k, (lo, hi) in PARAM_LIMITS.items():    # parámetros fijados a mano, dentro de sus límites
        try:
            v = float(((e or {}).get("params") or {}).get(k))
        except (TypeError, ValueError):
            continue
        if lo <= v <= hi:
            params[k] = v if k == "link_p" else int(v)
    if params:
        out["params"] = params
    plantas = {}
    for it, d in ((e or {}).get("plantas") or {}).items():      # paradas quitadas de la vuelta de una sola planta
        try:
            off = [xy(v) for v in (d or {}).get("off") or []]
            if off:
                plantas[str(int(it))] = {"off": off}
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
    if plantas:
        out["plantas"] = plantas
    return out


def save_edits(work_dir, mapid, e):
    """Guarda las ediciones de un mapa (saneadas) y devuelve todas."""
    all_ = load_edits(work_dir)
    e = clean_edits(e)
    if e["ops"] or e["orden"] or e["zonas"] or e["bajadas"] or e["ajuste"] or e.get("obs") or e.get("params"):
        all_[str(mapid)] = e
    else:
        all_.pop(str(mapid), None)
    tmp = os.path.join(work_dir, EDITS_FILE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(all_, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(work_dir, EDITS_FILE))
    return all_


def write_base(work_dir, market, points, node_items, val, picks, rate_gph, kinds, maps):
    """Deja en work/ruta_base.json lo que hizo falta para la ruta (nodos conocidos de los mapas que cuentan, lo
    que da cada tipo de nodo y lo que vale cada objeto), para que el panel la rehaga al editar."""
    pts = {k: {str(m): [list(p) for p in v] for m, v in ((points or {}).get(k) or {}).items() if maps is None or m in maps}
           for k in kinds}
    types = sorted({p[2] for by in pts.values() for v in by.values() for p in v})
    nodes = {str(t): (node_items(t) if node_items else None) for t in types}
    items = {i for d in nodes.values() if d for i in d} | {i for ps in (picks or {}).values() for p in ps for i in p["items"]}
    items |= ROAMING_ITEMS
    base = {"market": market, "kinds": list(kinds), "rate": rate_gph, "maps": sorted(maps) if maps is not None else None,
            "points": pts, "nodes": nodes, "val": {str(i): val(i) for i in sorted(items, key=int)}}
    with open(os.path.join(work_dir, BASE_FILE), "w", encoding="utf-8") as fh:
        json.dump(base, fh)
    return base


def load_base(work_dir):
    try:
        with open(os.path.join(work_dir, BASE_FILE), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_params(work_dir, ruta):
    """Deja en work/ruta_params.json lo aprendido de cada mapa (estado, observaciones, horquilla y si se usa) y sus
    nodos enlazados, para verlo fuera del juego. Devuelve lo escrito."""
    out = {}
    for m, r in sorted((ruta or {}).items()):
        p = r.get("params") or {}
        if not p.get("n") and not r.get("links") and not ((p.get("node") or {}).get("learn") or {}).get("n"):
            continue
        g = r["groups"]
        out[str(m)] = {"params": r.get("params"),
                       "links": [{"manual": l["manual"], "pts": [g[a]["nodes"][b]["pts"][0] for a, b in l["nodes"]],
                                  "pairs": [{k: c[k] for k in ("n", "both", "p")} for c in l["pairs"]]} for l in r.get("links") or []]}
    try:
        os.makedirs(work_dir, exist_ok=True)
        with open(os.path.join(work_dir, PARAMS_FILE), "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return out


def from_base(base, picks, sizes, edits=None, maps=None, obs=None, real=None):
    """La ruta con la base guardada: lo mismo que hace el plan, con las recogidas y las ediciones de ahora."""
    points = {k: {int(m): [tuple(p) for p in v] for m, v in by.items()} for k, by in (base.get("points") or {}).items()}
    nodes = {int(t): ({int(i): q for i, q in d.items()} if d else None) for t, d in (base.get("nodes") or {}).items()}
    vals = {int(i): v for i, v in (base.get("val") or {}).items()}
    allowed = set(base["maps"]) if base.get("maps") is not None else None
    if maps is not None:
        allowed = set(maps) if allowed is None else allowed & set(maps)
    return build(points, picks, sizes, lambda i: vals.get(int(i)), base.get("rate"), lambda t: nodes.get(t),
                 tuple(base.get("kinds") or ("herb",)), allowed, edits, obs, real)
