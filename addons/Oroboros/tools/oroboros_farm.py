#!/usr/bin/env python3
"""
Oroboros: dónde farmear (docs/farmeo.md). Estimación inicial con AzerothCore, solo de materiales.
Lo medido en el juego manda sobre esta estimación (se combina en el plan).

Uso:
  python oroboros_farm.py --descargar              # baja AzerothCore a work/fuentes/azerothcore (≈45 MB)
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AC_DIR = os.path.normpath(os.path.join(HERE, "..", "work", "fuentes", "azerothcore"))

# Suposiciones de partida (docs/farmeo.md); lo medido las sustituye
KPH_BASE = 40               # muertes por hora a tu mismo nivel
KPH_PER_LEVEL = 0.10        # +10 % por cada nivel por debajo
KPH_MAX_FACTOR = 2.0
SPAWN_FACTOR = 0.5          # no te encuentras todas las apariciones
ELITE_SHARE = 0.30          # subzona con ≥ 30 % de élites: «zona de élites», fuera
LEVEL_ABOVE, LEVEL_BELOW = 1, 12
GPH_SPREAD = 0.30           # rango ±30 % de la estimación
CAPITALS = {1519, 1537, 1657, 1637, 1638, 1497}
CELL = 400                  # cuadrícula de agrupación, en metros del continente (AzerothCore no trae subzonas)
CITY_SHARE = 0.20           # cuadrícula con ≥ 20 % de PNJ con servicios: ciudad o campamento, fuera
GATHER_NPH = 30             # nodos por hora en un mapa con nodos densos
DENSE_NODES = 200           # nodos conocidos de una profesión a partir de los que un mapa es «denso»
MATERIAL_CLASSES = {0, 5, 7}    # consumibles, componentes, artículos de comercio
NOT_ATTACKABLE = 0x2 | 0x100 | 0x02000000


def _allowed(it):
    if not it:
        return False
    if it["class"] == 12:           # objetos de misión
        return False
    return it["quality"] == 0 or it["class"] in MATERIAL_CLASSES


def _unit(item, it, prices):
    if it["quality"] == 0:
        return it["sell"] or 0
    p = prices.get(item)
    if p and p.get("value"):
        return p["value"]
    return it["sell"] or 0


def loot_qty(ac, table, entry, depth=0, _memo=None):
    """{itemID: cantidad esperada} por tirada de esa tabla de botín (con grupos y referencias)."""
    _memo = {} if _memo is None else _memo
    key = (id(table), entry)
    if key in _memo:
        return _memo[key]
    out = {}
    rows = [r for r in table.get(entry, []) if r["mode"] & 1 and not r["quest"] and r["chance"] >= 0]
    groups = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)
    for g, rs in groups.items():
        if g == 0:
            probs = [(r, r["chance"] / 100) for r in rs]
        else:
            explicit = [r for r in rs if r["chance"] > 0]
            zeros = [r for r in rs if r["chance"] == 0]
            rest = max(0.0, 100 - sum(r["chance"] for r in explicit))
            probs = [(r, r["chance"] / 100) for r in explicit] + [(r, rest / 100 / len(zeros)) for r in zeros]
        for r, p in probs:
            if p <= 0:
                continue
            if r["reference"] and depth < 5:
                sub = loot_qty(ac, ac["refs"], r["reference"], depth + 1, _memo)
                for it, q in sub.items():
                    out[it] = out.get(it, 0) + p * r["max"] * q
            elif not r["reference"]:
                out[r["item"]] = out.get(r["item"], 0) + p * (r["min"] + r["max"]) / 2
    _memo[key] = out
    return out


def mob_value(ac, entry, prices, skinning=False):
    """Valor por muerte: oro medio + materiales (el equipo no se estima). {copper, gold, qty}."""
    t = ac["templates"][entry]
    qty = {}
    for table, lid in ((ac["loot"], t["lootid"]), (ac["skin"], t["skinloot"] if skinning else 0)):
        if lid:
            for it, q in loot_qty(ac, table, lid).items():
                if _allowed(ac["items"].get(it)):
                    qty[it] = qty.get(it, 0) + q
    gold = ((t["mingold"] or 0) + (t["maxgold"] or 0)) / 2
    copper = gold + sum(q * _unit(it, ac["items"][it], prices) for it, q in qty.items())
    return {"copper": copper, "gold": gold, "qty": qty}


def _sell(ac, qty_h, prices):
    """Valor por hora de cada objeto: lo que pasa del volumen diario de la subasta se vende al vendedor.
    Devuelve ([(itemID, cantidad, valor)] de más a menos valor, saturado)."""
    saturated, items_h = False, []
    for it, q in qty_h.items():
        info = ac["items"].get(it)
        if not info:
            continue
        unit = _unit(it, info, prices)
        vol = (prices.get(it) or {}).get("vol")
        if vol is not None and info["quality"] > 0 and q > vol:
            value = vol * unit + (q - vol) * (info["sell"] or 0)
            saturated = True
        else:
            value = q * unit
        items_h.append((it, q, value))
    items_h.sort(key=lambda x: -x[2])
    return items_h, saturated


def _drain(qty, drains, ac, prices):
    """Lo que dejaría de más vender en la vaciada (docs/vaciadas.md): {"extra", "items"} o None. No cambia el
    orden de las zonas: es una orden de 24 h que puede no entrar."""
    if not drains:
        return None
    import oroboros_vaciadas
    val = {it: unit_value(it, ac, prices) for it in qty if it in drains}
    total, rows = oroboros_vaciadas.extra(qty, drains, val)
    return {"extra": total, "items": [list(r) for r in rows[:3]]} if total > 0 else None


def node_qty(ac, name):
    """{itemID: cantidad esperada} por nodo con ese nombre, o None si AzerothCore no lo conoce."""
    lids = ac["nodes"].get(name)
    if not lids:
        return None
    qty = {}
    for lid in lids:            # varios botines con el mismo nombre: la media
        for it, q in loot_qty(ac, ac["goloot"], lid).items():
            qty[it] = qty.get(it, 0) + q / len(lids)
    return qty


_SKILLS = None


def gather_skills():
    """Nivel de profesión de cada nodo (tools/gather_skill.json; valores del clásico, sin comprobar en Forever)."""
    global _SKILLS
    if _SKILLS is None:
        import json
        with open(os.path.join(HERE, "gather_skill.json"), encoding="utf-8") as fh:
            _SKILLS = json.load(fh)
    return _SKILLS


def gathering(gm, ac, prices, profs, drains=None):
    """Mapas de recolección ordenados por oro por hora. gm: gathermate.load.
    profs: {"herb": nivel, "mine": nivel} (nivel None = sin comprobar) o un conjunto {"herb", "mine"}.
    Fuera: los nodos por encima de tu nivel y los raros (Loto negro). Nodos por hora: GATHER_NPH, menos si el mapa
    tiene pocos nodos que puedas recoger."""
    if not isinstance(profs, dict):
        profs = {k: None for k in profs}
    sk = gather_skills()
    out = []
    for kind in sorted(profs):
        skill = profs[kind]
        for mapid, all_nodes in gm.get(kind, {}).items():
            nodes, above, rare, unchecked = {}, [], [], []
            for nid, n in all_nodes.items():
                name = gm["names"].get(nid, str(nid))
                req = sk.get(kind, {}).get(name)
                if name in sk.get("rare", []):
                    rare.append(name)
                elif skill is not None and req is not None and req > skill:
                    above.append(name)
                else:
                    if req is None:
                        unchecked.append(name)
                    nodes[nid] = n
            total = sum(nodes.values())
            if not total:
                continue
            nph = GATHER_NPH * min(1.0, total / DENSE_NODES)
            qty_h, unvalued = {}, []
            for nid, n in nodes.items():
                name = gm["names"].get(nid, str(nid))
                q = node_qty(ac, name)
                if q is None:
                    unvalued.append(name)
                    continue
                for it, x in q.items():
                    qty_h[it] = qty_h.get(it, 0) + nph * n / total * x
            items_h, saturated = _sell(ac, qty_h, prices)
            out.append({"map": mapid, "kind": kind, "nodes": total, "nph": nph, "drain": _drain(qty_h, drains, ac, prices),
                        "gph": sum(v for _, _, v in items_h), "top_items": items_h[:3],
                        "unvalued": sorted(unvalued), "saturated": saturated, "skill": skill,
                        "above_skill": sorted(above), "rare": sorted(rare), "unchecked": sorted(unchecked)})
    out.sort(key=lambda r: -r["gph"])
    return out


def _in_pool(t, zone, mapid):
    return (t and t["npcflag"] == 0 and (t["lootid"] or t["maxgold"]) and zone not in CAPITALS
            and mapid in (0, 1) and t["type"] != 8 and not (t["unit_flags"] or 0) & NOT_ATTACKABLE)


def estimate(ac, prices, level, skinning=False):
    """Subzonas ordenadas por oro por hora estimado para un personaje de ese nivel."""
    areas = {}
    for entry, mapid, zone, area, respawn, x, y in ac["spawns"]:
        t = ac["templates"].get(entry)
        if not t or mapid not in (0, 1):
            continue
        key = (mapid, int(x // CELL), int(y // CELL))
        a = areas.setdefault(key, {"pool": 0, "elite": 0, "mobs": {}, "all": 0, "service": 0, "xs": [], "ys": []})
        a["all"] += 1
        if t["npcflag"]:
            a["service"] += 1
        if not _in_pool(t, zone, mapid):
            continue
        a["pool"] += 1
        if t["rank"] in (1, 2):
            a["elite"] += 1
        if t["rank"] == 0 and t["maxlevel"] <= level + LEVEL_ABOVE and t["minlevel"] >= level - LEVEL_BELOW:
            m = a["mobs"].setdefault(entry, {"n": 0, "respawn": 0})
            m["n"] += 1
            m["respawn"] += respawn or 300
            a["xs"].append(x)
            a["ys"].append(y)
    out, memo = [], {}
    for (mapid, cx, cy), a in areas.items():
        if not a["mobs"] or a["elite"] / a["pool"] >= ELITE_SHARE or a["service"] / a["all"] >= CITY_SHARE:
            continue
        total = sum(m["n"] for m in a["mobs"].values())
        kph = cap = gold_h = 0.0
        qty_h, mobs = {}, []
        for entry, m in a["mobs"].items():
            t = ac["templates"][entry]
            w = m["n"] / total
            if entry not in memo:
                memo[entry] = mob_value(ac, entry, prices, skinning)
            v = memo[entry]
            below = max(0, level - (t["minlevel"] + t["maxlevel"]) / 2)
            kph += w * KPH_BASE * min(KPH_MAX_FACTOR, 1 + KPH_PER_LEVEL * below)
            cap += m["n"] * 3600 / max(1, m["respawn"] / m["n"]) * SPAWN_FACTOR
            mobs.append({"entry": entry, "name": t["name"], "share": w, "per_kill": v["copper"],
                         "levels": (t["minlevel"], t["maxlevel"])})
        kph = min(kph, cap)
        for entry, m in a["mobs"].items():
            w = m["n"] / total
            v = memo[entry]
            gold_h += kph * w * v["gold"]
            for it, q in v["qty"].items():
                qty_h[it] = qty_h.get(it, 0) + kph * w * q
        items_h, saturated = _sell(ac, qty_h, prices)
        gph = gold_h + sum(v for _, _, v in items_h)
        levels = (min(x["levels"][0] for x in mobs), max(x["levels"][1] for x in mobs))
        out.append({"map": mapid, "cell": (cx, cy), "x": sum(a["xs"]) / len(a["xs"]), "y": sum(a["ys"]) / len(a["ys"]),
                    "levels": levels, "kph": kph, "gph": gph,
                    "gph_range": (gph * (1 - GPH_SPREAD), gph * (1 + GPH_SPREAD)), "spawns": total,
                    "mobs": sorted(mobs, key=lambda x: -x["share"]), "top_items": items_h[:3], "saturated": saturated})
    out.sort(key=lambda r: -r["gph"])
    return out


# ----------------------------------------------------------------------
# Lo medido en el juego (Farm.lua → archivo) y su combinación con la estimación
# ----------------------------------------------------------------------
CONF_KILLS = 30             # con 30 muertes, lo medido sustituye a la estimación
CONF_SECS = 1200            # y con 20 minutos activos, confianza alta
MIN_SECS = 300              # con menos de 5 minutos en la zona no se da oro por hora
SUBS_MAX = 8                # subzonas que se enseñan de cada zona (en la página y en el juego)
VISITS_SHOWN = 8            # últimas visitas que se enseñan
HERB_WORDS = ("herbor", "herbal", "botán", "botan")    # en Forever en español: «Botánica»
MINE_WORDS = ("miner", "mining")


def unit_value(item, ac, prices):
    """Valor de una unidad a precio de hoy: subasta, o vendedor para grises y lo que no tiene precio en la subasta."""
    p = prices.get(item) or {}
    info = ac["items"].get(item) if ac else None
    vendor = p.get("vendor") or (info and info["sell"]) or 0
    if p.get("quality") == 0 or (info and info["quality"] == 0):
        return vendor
    return p.get("value") or vendor


def read_measured(archive, market):
    """Lo medido, del archivo: {"visits": [{char, t0, t1, zone, map, secs, kills, nodes, subs}], "npcs": {npc: {name, lvl,
    cls}}, …} y los totales del método anterior al 16/12, sin entrada ni salida: "mobs" y "gather"."""
    import json
    import sqlite3
    out = {"mobs": [], "npcs": {}, "places": {}, "maps": {}, "gather": [], "visits": [], "qfix": None, "sales": {}}
    if not archive or not os.path.exists(archive):
        return out
    import oroboros_ruta
    con = sqlite3.connect(archive)
    try:
        out["qfix"] = oroboros_ruta.qfix(con)
        try:        # lo cobrado en la subasta (libro del juego, todos los personajes): {objeto: [(t, unidades, cobre)]}
            for it, t, q, total in con.execute("SELECT item_id, t, qty, total FROM trades WHERE op = 'SELL' ORDER BY t"):
                out["sales"].setdefault(int(it), []).append((t, q or 0, total or 0))
        except sqlite3.OperationalError:
            pass
        for key, field in (("farm_places", "places"), ("farm_maps", "maps")):
            row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            if row:
                out[field] = json.loads(row[0])
        cols = [r[1] for r in con.execute("PRAGMA table_info(farm_mobs)")]
        span = "f.span" if "span" in cols else "0"
        rows = con.execute(f"SELECT f.npc, f.sub, f.zone, f.map, f.kills, f.secs, f.copper, f.items, {span} FROM farm_mobs f "
                           "JOIN markets m ON m.market_id = f.market_id WHERE m.key = ?", (market,)).fetchall()
        npcs = con.execute("SELECT npc, name, lvl, cls FROM farm_npcs").fetchall()
        try:
            gcols = [r[1] for r in con.execute("PRAGMA table_info(farm_gather)")]
            gspan = "g.span" if "span" in gcols else "0"
            gat = con.execute(f"SELECT g.sub, g.zone, g.map, g.nodes, g.secs, g.items, {gspan} FROM farm_gather g "
                              "JOIN markets m ON m.market_id = g.market_id WHERE m.key = ?", (market,)).fetchall()
        except sqlite3.OperationalError:    # archivo sin el tiempo de recolección
            gat = []
        try:
            vis = con.execute("SELECT v.char, v.t0, v.t1, v.zone, v.map, v.secs, v.kills, v.nodes, v.subs FROM farm_visits v "
                              "JOIN markets m ON m.market_id = v.market_id WHERE m.key = ? ORDER BY v.t0", (market,)).fetchall()
        except sqlite3.OperationalError:    # archivo anterior a las visitas
            vis = []
    except sqlite3.OperationalError:        # archivo anterior al farmeo
        return out
    finally:
        con.close()
    for npc, sub, zone, mapid, kills, secs, copper, items, sp in rows:
        out["mobs"].append({"npc": npc, "sub": sub, "zone": zone, "map": mapid, "kills": kills or 0, "secs": secs or 0,
                            "copper": copper or 0, "items": {int(k): v for k, v in json.loads(items or "{}").items()},
                            "span": sp or 0})
    out["npcs"] = {n: {"name": name, "lvl": lvl, "cls": cls} for n, name, lvl, cls in npcs}
    # lo recogido de nodos antes del arreglo del 26/12 estaba a la mitad (ver oroboros_ruta.qfix): se corrige aquí
    cut = (out["qfix"] or {}).get("t") or 0
    X = oroboros_ruta.GATHER_X
    for sub, zone, mapid, nodes, secs, items, sp in gat:
        out["gather"].append({"sub": sub, "zone": zone, "map": mapid, "nodes": nodes or 0, "secs": secs or 0, "span": sp or 0,
                              "items": {int(k): v * (X if cut else 1) for k, v in json.loads(items or "{}").items()}})
    ints = lambda d, x=1: {int(k): v * x for k, v in (d or {}).items()}
    for char, t0, t1, zone, mapid, secs, kills, nodes, subs in vis:
        x = X if t0 < cut else 1
        subs = {name: dict(b, items=ints(b["items"], x), mobs={int(n): dict(m, items=ints(m["items"])) for n, m in b["mobs"].items()})
                for name, b in json.loads(subs or "{}").items()}
        out["visits"].append({"char": char, "t0": t0, "t1": t1, "zone": zone, "map": mapid, "secs": secs or 0,
                              "kills": kills or 0, "nodes": nodes or 0, "subs": subs, "x2": x > 1})
    return out


RATE_MIN_SECS = 60              # con menos de un minuto medido no hay ritmo
RATE_LOW_SECS = 30 * 60         # menos de media hora: confianza baja
RATE_HIGH_SECS = 2 * 3600       # dos horas o más: confianza alta
TOWN_MIN_PER_H = 10             # viajes a vender, reparar y vaciar bolsas: minutos por cada hora de farmeo


def chunks(meas):
    """Todo lo medido en trozos iguales: {zone, map, sub, old, secs, kills, nodes, mobs: {npc: {kills, copper, items}},
    copper (total), items (lo recogido)}. Uno por subzona de cada visita y uno por fila del método anterior (old),
    cuyo tiempo son los huecos de hasta 10 minutos entre botines: es aproximado y a veces falta (secs = 0)."""
    out = []
    for v in meas.get("visits") or []:
        for name, b in v["subs"].items():
            out.append({"zone": v["zone"], "map": v["map"], "sub": name, "old": False, "secs": b["secs"], "kills": b["kills"],
                        "x2": v.get("x2"),
                        "nodes": b["nodes"], "mobs": b["mobs"], "copper": b["copper"], "items": b["items"]})
    for m in meas.get("mobs") or []:
        out.append({"zone": m["zone"], "map": m.get("map"), "sub": m["sub"], "old": True, "kills": m["kills"], "nodes": 0,
                    "secs": max(m.get("secs") or 0, m.get("span") or 0), "copper": m["copper"] or 0, "items": {},
                    "mobs": {m["npc"]: {"kills": m["kills"], "copper": m["copper"] or 0, "items": m["items"]}}})
    for g in meas.get("gather") or []:
        out.append({"zone": g["zone"], "map": g.get("map"), "sub": g["sub"], "old": True, "kills": 0, "nodes": g["nodes"],
                    "secs": max(g.get("secs") or 0, g.get("span") or 0), "copper": 0, "items": g["items"], "mobs": {}})
    return out


def chunk_value(c, ac, prices):
    """(lo que dejaron las criaturas, lo recogido), en cobre, a precio de hoy."""
    val = lambda items: sum(q * unit_value(it, ac, prices) for it, q in items.items())
    mobs = sum(m["copper"] + val(m["items"]) for m in c["mobs"].values())
    return mobs, c["copper"] - sum(m["copper"] for m in c["mobs"].values()) + val(c["items"])


def farm_rate(meas, ac, prices, overhead=None):
    """Oro por hora farmeando: todo lo que cayó (criaturas y plantas) entre todo el tiempo en las zonas, de la entrada
    a la salida. Es el mínimo que el plan pide a cualquier propuesta. None con menos de un minuto medido.
    Los descansos y movimientos ya están dentro del tiempo de la visita; se suman los viajes a vender (TOWN_MIN_PER_H,
    o catalog.json["farm_overhead"]["town_min_per_h"]). Lo del método anterior sin tiempo no cuenta."""
    town = (overhead or {}).get("town_min_per_h", TOWN_MIN_PER_H)
    mobs, gather = {"value": 0.0, "n": 0}, {"value": 0.0, "n": 0}
    secs = old_secs = 0
    for c in chunks(meas):
        if c["old"] and not c["secs"]:
            continue
        vm, vg = chunk_value(c, ac, prices)
        mobs["value"] += vm; mobs["n"] += c["kills"]
        gather["value"] += vg; gather["n"] += c["nodes"]
        secs += c["secs"]
        old_secs += c["secs"] if c["old"] else 0
    if secs < RATE_MIN_SECS:
        return None
    real = secs - old_secs          # la confianza alta, solo con visitas de verdad
    conf = "alta" if real >= RATE_HIGH_SECS else "media" if secs >= RATE_LOW_SECS else "baja"
    zone_gph = (mobs["value"] + gather["value"]) / secs * 3600
    return {"gph": zone_gph / (1 + town / 60), "gph_zone": zone_gph, "secs": secs, "old_secs": old_secs, "conf": conf,
            "visits": len(meas.get("visits") or []), "town_min_per_h": town, "mobs": mobs, "gather": gather}


def _gph(value, secs):
    return value / secs * 3600 if secs >= MIN_SECS else None


def _top(qty, ac, prices, n=3):
    rows = [(it, q, q * unit_value(it, ac, prices)) for it, q in qty.items()]
    return sorted(rows, key=lambda x: -x[2])[:n]


def measured_zones(meas, ac, prices, drains=None):
    """«Donde ya has farmeado»: por zona y, dentro, por subzona, criatura y lo recogido. Oro por hora = lo que cayó entre
    el tiempo desde que entras hasta que sales. Lo del método anterior va en filas aparte (old), siempre de confianza baja.
    Es la misma lista en la página y en /oro farmear."""
    npcs, zones = meas.get("npcs") or {}, {}
    for c in chunks(meas):
        z = zones.setdefault((c["zone"] or "?", c["old"]), {
            "zone": c["zone"] or "?", "old": c["old"], "map": c["map"], "value": 0.0, "timed": 0.0, "secs": 0, "kills": 0,
            "nodes": 0, "gathered": 0.0, "qty": {}, "gqty": {}, "subs": {}, "mobs": {}, "copper": 0, "x2": False})
        z["copper"] += c["copper"]
        z["x2"] = z["x2"] or bool(c.get("x2"))
        vm, vg = chunk_value(c, ac, prices)
        s = z["subs"].setdefault(c["sub"] or z["zone"], {"sub": c["sub"] or z["zone"], "value": 0.0, "timed": 0.0, "secs": 0,
                                                       "kills": 0, "nodes": 0, "qty": {}})
        for o in (z, s):
            o["value"] += vm + vg
            o["timed"] += vm + vg if c["secs"] or not c["old"] else 0      # sin tiempo, no sube el oro por hora
            for k in ("secs", "kills", "nodes"):
                o[k] += c[k]
        z["gathered"] += vg
        for it, q in c["items"].items():
            for d in (z["qty"], z["gqty"], s["qty"]):
                d[it] = d.get(it, 0) + q
        for npc, m in c["mobs"].items():
            r = z["mobs"].setdefault(npc, {"kills": 0, "copper": 0, "qty": {}})
            r["kills"] += m["kills"]; r["copper"] += m["copper"]
            for it, q in m["items"].items():
                for d in (z["qty"], s["qty"], r["qty"]):
                    d[it] = d.get(it, 0) + q
    # Lo cobrado de verdad (26/12): cada venta de la subasta desde la primera visita se reparte entre las zonas en
    # proporción a lo que se sacó allí de ese objeto. Si se vendió más de lo sacado (comprado, fabricado), el resto no
    # es de ninguna zona. Lo sacado y aún sin vender cuenta al precio de hoy.
    first = min((v["t0"] for v in meas.get("visits") or []), default=None)
    sold = {}
    for it, rows in (meas.get("sales") or {}).items():
        rows = [r for r in rows if first is not None and r[0] >= first]
        if rows:
            sold[it] = (sum(r[1] for r in rows), sum(r[2] for r in rows))
    got = {}
    for z in zones.values():
        if not z["old"]:
            for it, q in z["qty"].items():
                got[it] = got.get(it, 0) + q
    for z in zones.values():
        z["sold"] = z["unsold"] = 0.0
        z["sold_items"] = {}
        if z["old"]:
            continue
        for it, q in z["qty"].items():
            units, total = sold.get(it, (0, 0))
            cash = total * q / max(got[it], units) if units else 0.0
            left = max(0, got[it] - units) * q / got[it]
            z["sold"] += cash
            z["unsold"] += left * unit_value(it, ac, prices)
            if cash:
                z["sold_items"][it] = cash
    out = []
    for z in zones.values():
        mobs = []
        for npc, r in z["mobs"].items():
            t = ((ac or {}).get("templates") or {}).get(npc)
            n = npcs.get(npc) or {}
            value = r["copper"] + sum(q * unit_value(it, ac, prices) for it, q in r["qty"].items())
            mobs.append({"npc": npc, "name": n.get("name") or (t and t["name"]) or f"npc:{npc}",
                         "level": n.get("lvl") or (t and t["maxlevel"]), "cls": n.get("cls"), "kills": r["kills"], "value": value,
                         "per_kill": value / r["kills"] if r["kills"] else None, "top_items": _top(r["qty"], ac, prices)})
        mobs.sort(key=lambda x: -x["value"])
        subs = [{"sub": s["sub"], "value": s["value"], "secs": s["secs"], "kills": s["kills"], "nodes": s["nodes"],
                 "gph": _gph(s["timed"], s["secs"]), "top_items": _top(s["qty"], ac, prices)}
                for s in z["subs"].values() if s["kills"] or s["nodes"]]
        subs.sort(key=lambda x: -x["value"])
        conf = "baja" if z["old"] or z["secs"] < RATE_LOW_SECS else "media" if z["secs"] < RATE_HIGH_SECS else "alta"
        out.append({"zone": z["zone"], "old": z["old"], "map": z["map"], "value": z["value"], "secs": z["secs"],
                    "kills": z["kills"], "nodes": z["nodes"], "gph": _gph(z["timed"], z["secs"]), "confidence": conf,
                    # cobrado + sin vender + las monedas que cayeron; None en lo antiguo, que no tiene fechas
                    "sold": z["sold"], "unsold": z["unsold"],
                    "real": None if z["old"] else z["sold"] + z["unsold"] + z["copper"],
                    "gph_real": None if z["old"] else _gph(z["sold"] + z["unsold"] + z["copper"], z["secs"]),
                    "sold_items": sorted(([it, round(c)] for it, c in z["sold_items"].items()), key=lambda r: -r[1])[:5],
                    "x2": z["x2"], "drain": _drain(z["qty"], drains, ac, prices),
                    "visits": sum(1 for v in meas.get("visits") or [] if v["zone"] == z["zone"]) if not z["old"] else 0,
                    "top_items": _top(z["qty"], ac, prices), "subs": subs[:SUBS_MAX], "mobs": mobs,
                    "gather": {"nodes": z["nodes"], "value": z["gathered"], "items": _top(z["gqty"], ac, prices, 20)}})
    # primero las visitas, luego lo antiguo; dentro, lo que tiene muestra y, a igualdad, lo que más deja por hora
    out.sort(key=lambda x: (x["old"], x["confidence"] == "baja", -(x["gph"] if x["gph"] is not None else -1), -x["value"]))
    return out


def last_visits(meas, ac, prices, n=VISITS_SHOWN):
    """Las últimas visitas, de la más reciente a la más antigua: entrada, salida y lo que dejaron."""
    out = []
    for v in sorted(meas.get("visits") or [], key=lambda v: -v["t0"])[:n]:
        value, qty = 0.0, {}
        for c in chunks({"visits": [v]}):
            value += sum(chunk_value(c, ac, prices))
            for items in [c["items"]] + [m["items"] for m in c["mobs"].values()]:
                for it, q in items.items():
                    qty[it] = qty.get(it, 0) + q
        out.append({"char": v["char"], "zone": v["zone"], "t0": v["t0"], "t1": v["t1"], "secs": v["secs"], "kills": v["kills"],
                    "nodes": v["nodes"], "value": value, "gph": _gph(value, v["secs"]), "top_items": _top(qty, ac, prices)})
    return out


def mob_rows(meas):
    """Muertes y botín por criatura de las visitas y del método anterior, para corregir la estimación. El tiempo de cada
    subzona se reparte según sus muertes y nodos."""
    out = list(meas.get("mobs") or [])
    for c in chunks({"visits": meas.get("visits")}):
        n = c["kills"] + c["nodes"]
        for npc, m in c["mobs"].items():
            out.append({"npc": npc, "sub": c["sub"], "zone": c["zone"], "map": c["map"], "kills": m["kills"], "copper": m["copper"],
                        "items": m["items"], "secs": c["secs"] * m["kills"] / n if n else 0})
    return out


def per_npc(mobs):
    """Suma lo medido de cada criatura en todas las subzonas: {npc: {kills, secs, copper, items}}."""
    out = {}
    for m in mobs:
        o = out.setdefault(m["npc"], {"kills": 0, "secs": 0, "copper": 0, "items": {}})
        for k in ("kills", "secs", "copper"):
            o[k] += m[k]
        for it, q in m["items"].items():
            o["items"][it] = o["items"].get(it, 0) + q
    return out


def combine(est_rows, by_npc, ac, prices):
    """Estimación de cada cuadrícula corregida con lo medido de sus criaturas.
    Peso de lo medido W = Σ(peso de la criatura × min(1, muertes/30)); oro/h = W × medido + (1 − W) × estimado,
    donde «medido» usa el oro y los objetos que de verdad soltaron (al mismo ritmo de muertes)."""
    out = []
    for r in est_rows:
        W, kills, secs, gold_h, qty_h, mobs = 0.0, 0, 0, 0.0, {}, []
        all_measured = True
        for mob in r["mobs"]:
            m = by_npc.get(mob["entry"])
            share, mob = mob["share"], dict(mob)
            if m and m["kills"]:
                w = min(1.0, m["kills"] / CONF_KILLS)
                W += share * w
                kills, secs = kills + m["kills"], secs + m["secs"]
                gold_h += r["kph"] * share * m["copper"] / m["kills"]
                for it, q in m["items"].items():
                    qty_h[it] = qty_h.get(it, 0) + r["kph"] * share * q / m["kills"]
                mob["measured"] = {"kills": m["kills"], "per_kill": (m["copper"] + sum(
                    q * unit_value(it, ac, prices) for it, q in m["items"].items())) / m["kills"]}
                all_measured = all_measured and m["kills"] >= CONF_KILLS
            else:
                all_measured = False
                v = mob_value(ac, mob["entry"], prices)
                gold_h += r["kph"] * share * v["gold"]
                for it, q in v["qty"].items():
                    qty_h[it] = qty_h.get(it, 0) + r["kph"] * share * q
            mobs.append(mob)
        c = dict(r, mobs=mobs)
        if W > 0:
            items_h, _ = _sell(ac, qty_h, prices)
            measured_gph = gold_h + sum(v for _, _, v in items_h)
            c["gph"] = W * measured_gph + (1 - W) * r["gph"]
            spread = GPH_SPREAD * (1 - min(1.0, W)) + 0.10 * min(1.0, W)
            c["gph_range"] = (c["gph"] * (1 - spread), c["gph"] * (1 + spread))
            if W >= 1 - 1e-9:
                c["top_items"] = items_h[:3]
        full = W >= 1 - 1e-9
        c["source"] = "medido" if full else "mixto" if W > 0 else "estimado"
        c["confidence"] = ("alta" if full and all_measured and secs >= CONF_SECS else "media") if W > 0 else "baja"
        c["measured_weight"] = min(1.0, W)
        out.append(c)
    out.sort(key=lambda x: -x["gph"])
    return out


def gather_kinds(professions):
    """Profesiones de recolección del personaje ({nombre: {skill, …}}, en español o inglés) → {"herb": nivel, "mine": nivel}."""
    out = {}
    for name, p in (professions or {}).items():
        low = name.lower()
        skill = (p or {}).get("skill") if isinstance(p, dict) else None
        if any(w in low for w in HERB_WORDS):
            out["herb"] = skill
        if any(w in low for w in MINE_WORDS):
            out["mine"] = skill
    return out


def farm_plan(ac, gm, prices, chars, meas, explore_n=10, gather_n=5, drains=None):
    """Bloque «farm» del plan: lo medido (común) y, por personaje, «por explorar» y «recolección»."""
    by = per_npc(mob_rows(meas))
    out = {"zones": measured_zones(meas, ac, prices, drains), "visits": last_visits(meas, ac, prices),
           "has_ac": ac is not None, "has_gm": gm is not None, "chars": {}}
    for ck, c in chars.items():
        level = c.get("level")
        explore = combine(estimate(ac, prices, level), by, ac, prices)[:explore_n] if ac and level else []
        kinds = gather_kinds(c.get("professions"))
        gather = gathering(gm, ac, prices, kinds, drains)[:gather_n] if ac and gm and kinds else []
        out["chars"][ck] = {"level": level, "kinds": sorted(kinds), "skills": kinds, "explore": explore, "gather": gather}
    return out


# ----------------------------------------------------------------------
# Farmeo.lua: lo que lee el juego (panel /oro farmear y aviso al entrar en un sitio)
# ----------------------------------------------------------------------
BAND = 5                    # tramos de 5 niveles
MAX_LEVEL = 60
FARMEO_ROWS = 10            # sitios por tramo (los mismos que enseña la página)
SKILL_BAND = 25             # tramos de nivel de profesión para la recolección
MAX_SKILL = 300
GATHER_ROWS = 5


def farmeo_data(ac, gm, prices, meas, farm=None):
    """Lo que va a Farmeo.lua. Con `farm` (el bloque del plan) lleva las mismas filas que la página: zonas, visitas y, por
    personaje, «por explorar» y «recolección». Los tramos de nivel son para un personaje que el plan aún no conoce."""
    farm = farm or farm_plan(ac, gm, prices, {}, meas)
    by = per_npc(mob_rows(meas))
    bands, gather = {}, {}
    if ac:
        for b in range(0, MAX_LEVEL + 1, BAND):
            level = max(1, min(MAX_LEVEL, b + BAND // 2))
            bands[b] = combine(estimate(ac, prices, level), by, ac, prices)[:FARMEO_ROWS]
        if gm:
            for kind in ("herb", "mine"):
                gather[kind] = {s: gathering(gm, ac, prices, {kind: s})[:GATHER_ROWS]
                                for s in range(0, MAX_SKILL + 1, SKILL_BAND)}
    return {"bands": bands, "gather": gather, "chars": farm["chars"], "zones": farm["zones"], "visits": farm["visits"],
            "upto": max([v["t1"] for v in meas.get("visits") or []], default=0)}


def write_farmeo(path, fd, now=None):
    """Escribe Oroboros/Farmeo.lua (ignorado en git). Devuelve su tamaño en bytes."""
    import time
    from oroboros_summary import lua_str
    n = lambda x: "nil" if x is None else str(int(round(x)))
    ids = lambda items: "{" + ",".join(str(it) for it, _, _ in items) + "}"
    def place(r):
        mobs = ", ".join(m["name"] for m in r["mobs"][:3])
        return (f'{{m={r["map"]},cx={r["cell"][0]},cy={r["cell"][1]},x={n(r["x"])},y={n(r["y"])},'
                f'lv="{r["levels"][0]}-{r["levels"][1]}",g={n(r["gph"])},src="{r["source"]}",'
                f'conf="{r["confidence"]}",sat={"true" if r["saturated"] else "false"},'
                f'mobs={lua_str(mobs)},it={ids(r["top_items"])}}},')
    node = lambda g: f"{{map={g['map']},g={n(g['gph'])},nph={n(g['nph'])},it={ids(g['top_items'])}}},"
    amounts = lambda r: f'g={n(r["gph"])},v={n(r["value"])},secs={n(r["secs"])},kills={r["kills"]},nodes={r["nodes"]}'
    # objetos con su cantidad: {id, cantidad, id, cantidad, …}
    qtys = lambda items: "{" + ",".join(f"{it},{n(q)}" for it, q, _ in items) + "}"
    lines = ["-- Generado por tools/oroboros_farm.py (docs/farmeo.md). No editar.",
             f"OroborosFarmeo = {{ v = 2, t = {int(now or time.time())}, upto = {int(fd['upto'])}, cell = {CELL},", "bands = {"]
    for b, rows in sorted(fd["bands"].items()):
        lines += [f"[{b}] = {{"] + [place(r) for r in rows] + ["},"]
    lines += ["},", "gather = {"]
    for kind, by_skill in sorted(fd["gather"].items()):
        lines.append(f"{kind} = {{")
        lines += [f"[{s}] = {{" + "".join(node(g) for g in rows) + "}," for s, rows in sorted(by_skill.items())]
        lines.append("},")
    lines += ["},", "chars = {"]
    for ck, c in sorted(fd["chars"].items()):
        if not c["level"]:
            continue
        lines += [f'[{lua_str(ck)}] = {{ level = {c["level"]}, explore = {{'] + [place(r) for r in c["explore"]] + ["}, gather = {"]
        for kind in c["kinds"]:
            lines.append(f"{kind} = {{" + "".join(node(g) for g in c["gather"] if g["kind"] == kind) + "},")
        lines.append("} },")
    lines += ["},", "zones = {"]
    for z in fd["zones"]:
        subs = "".join(f'{{sub={lua_str(s["sub"])},{amounts(s)}}},' for s in z["subs"])
        lines.append(f'{{zone={lua_str(z["zone"])},old={"true" if z["old"] else "false"},{amounts(z)},vis={z["visits"]},'
                     f'conf="{z["confidence"]}",it={qtys(z["top_items"])},subs={{{subs}}}}},')
    lines += ["},", "visits = {"]
    for v in fd["visits"]:
        lines.append(f'{{zone={lua_str(v["zone"])},t0={v["t0"]},t1={v["t1"]},{amounts(v)},it={qtys(v["top_items"])}}},')
    lines.append("},")
    if fd.get("ruta"):
        import oroboros_ruta
        lines += oroboros_ruta.lua_lines(fd["ruta"])
    lines.append("}")
    text = "\n".join(lines) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return len(text.encode("utf-8"))


def item_ids(farm):
    """Objetos que aparecen en el bloque del plan (para ponerles nombre)."""
    ids = set()
    rows = list(farm["visits"])
    for z in farm["zones"]:
        rows += [z, {"top_items": z["gather"]["items"]}] + z["mobs"] + z["subs"]
    for c in farm["chars"].values():
        rows += c["explore"] + c["gather"]
    for r in rows:
        ids.update(it for it, _, _ in r["top_items"])
        ids.update(x[0] for x in (r.get("drain") or {}).get("items", ()))
    return ids


def route(archive, market, gm_base, ac, prices, farm, meas=None):
    """La ruta de reaparición de cada mapa (oroboros_ruta.py): los nodos de GatherMate2 de las profesiones de
    recolección que tiene algún personaje, afinados con lo apuntado en el juego. Solo los mapas donde se ha estado
    (visitas o apuntes) y los que el plan propone para recolectar: con todos, Farmeo.lua pesaría medio mega."""
    import gathermate
    import oroboros_ruta
    picks, sizes = oroboros_ruta.read_picks(archive, market)
    kinds = sorted({k for c in farm["chars"].values() for k in c["kinds"]})
    points = gathermate.load_points(gm_base) if gm_base and kinds else {}
    names = gathermate.load(gm_base)["names"] if gm_base and kinds else {}
    memo = {}
    def node_items(t):
        if t not in memo:
            memo[t] = node_qty(ac, names[t]) if ac and names.get(t) else None
        return memo[t]
    rate = farm.get("rate") or {}
    maps = set(picks) | {v["map"] for v in (meas or {}).get("visits") or [] if v.get("map")}
    maps |= {g["map"] for c in farm["chars"].values() for g in c["gather"]}
    val = lambda i: unit_value(i, ac, prices)
    work = os.path.dirname(os.path.abspath(archive)) if archive else None
    if work and picks:          # lo que el panel necesita para rehacer la ruta al editarla (pestaña Mapas)
        oroboros_ruta.write_base(work, market, points, node_items, val, picks, rate.get("gph"), kinds, maps)
    edits = oroboros_ruta.load_edits(work) if work else {}
    out = oroboros_ruta.build(points, picks, sizes, val, rate.get("gph"), node_items, kinds, maps, edits,
                              oroboros_ruta.read_obs(archive, market), oroboros_ruta.read_paths(archive, market))
    if work:
        oroboros_ruta.save_params(work, out)
    return out


def patch_ruta(path, ruta):
    """Cambia solo el bloque `ruta` de un Farmeo.lua ya escrito (lo usa el panel al editar los mapas). Devuelve
    False si el archivo no existe o no es de los nuestros."""
    import oroboros_ruta
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
    except OSError:
        return False
    while lines and not lines[-1]:
        lines.pop()
    if not lines or lines[-1] != "}" or not lines[0].startswith("-- Generado por tools/oroboros_farm.py"):
        return False
    new = oroboros_ruta.lua_lines(ruta)
    if "ruta = {" in lines:
        i = lines.index("ruta = {")
        j = lines.index("},", i)
        lines[i:j + 1] = new
    else:
        lines[-1:] = new + ["}"]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return True


def for_plan(data, archive, ac_dir=None, wow_path=None, farmeo_path=None):
    """plan["farm"] desde el Data del planificador. Sin AzerothCore solo sale lo medido.
    Con farmeo_path (y AzerothCore), escribe también Farmeo.lua para el juego."""
    import azerothcore
    import gathermate
    ac = azerothcore.load(ac_dir) if ac_dir and azerothcore.available(ac_dir) else None
    base = gathermate.find(wow_path) if wow_path else None
    gm = gathermate.load(base) if base else None
    prices = {}
    for i in data.prices:
        st = data.stats(i)
        prices[i] = {"value": st["mv"], "vol": st["vol"]}
    for i, it in data.items.items():        # lo que el juego sabe del objeto: precio de vendedor y calidad
        prices.setdefault(i, {"value": None, "vol": None}).update(vendor=it.get("vendor_sell"), quality=it.get("quality"))
    meas = read_measured(archive, data.market)
    farm = farm_plan(ac, gm, prices, {k: {"level": c["level"], "professions": data.professions.get(k, {})}
                                      for k, c in data.chars.items()}, meas, drains=getattr(data, "drains", None))
    farm["places"], farm["maps"] = meas["places"], meas["maps"]
    farm["rate"] = farm_rate(meas, ac, prices, (getattr(data, "catalog", None) or {}).get("farm_overhead"))
    ruta = route(archive, data.market, base, ac, prices, farm, meas)
    farm["ruta"] = {"maps": {m: {"groups": len(r["groups"]), "own": sum(1 for g in r["groups"] if g["src"] != "gm"),
                                 "sized": r["sized"]} for m, r in ruta.items()}}
    if farmeo_path and ac:
        fd = farmeo_data(ac, gm, prices, meas, farm)
        fd["ruta"] = ruta
        farm["farmeo_bytes"] = write_farmeo(farmeo_path, fd)
    names = {}
    for i in item_ids(farm):
        n = data.name(i)
        if n.startswith("item:") and ac and ac["items"].get(i):
            n = ac["items"][i].get("name") or n
        names[i] = n
    farm["names"] = names
    return farm


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--descargar", action="store_true", help="descargar (o actualizar) AzerothCore")
    ap.add_argument("--dir", default=AC_DIR)
    a = ap.parse_args()
    if a.descargar:
        import azerothcore
        azerothcore.download(a.dir)
        print(f"AzerothCore → {a.dir}")


if __name__ == "__main__":
    main()
