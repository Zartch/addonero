"""Mapas de farmeo: la capa de edición de grupos y rutas del panel de escritorio (pestaña Mapas).

Enseña los grupos de cada mapa donde has recogido algo, con tus recogidas y la vuelta, y guarda lo que cambias a
mano en work/ruta_edits.json: unir, partir, mover o quitar grupos, el orden de la vuelta y las zonas por las que no
se pasa. Lo editado manda sobre lo calculado (oroboros_ruta.py) y no se pierde al rehacer los datos. Al guardar se
reescribe el bloque `ruta` de Farmeo.lua, así que el juego lo ve con el siguiente /reload.

La ruta se rehace con la base que deja el plan (work/ruta_base.json), sin AzerothCore. Nada de esto actúa en el juego.
"""
import os
import sqlite3

import oroboros_ruta as R

FONDOS = (".png", ".jpg", ".jpeg", ".webp")     # work/mapas/<mapa>.png: una captura tuya del mapa, de fondo


def _names(archive, ids):
    out = {}
    if not ids or not archive or not os.path.exists(archive):
        return out
    con = sqlite3.connect(archive, timeout=30)
    try:
        q = "SELECT item_id, name FROM items WHERE item_id IN (%s)" % ",".join("?" * len(ids))
        out = {i: n for i, n in con.execute(q, sorted(ids)) if n}
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return out


def _map_names(work_dir):
    import json
    try:
        with open(os.path.join(work_dir, "plan.json"), encoding="utf-8") as fh:
            return (json.load(fh).get("farm") or {}).get("maps") or {}
    except (OSError, ValueError):
        return {}


def fondo(work_dir, mapid):
    """Ruta de la imagen de fondo de un mapa, o None."""
    for ext in FONDOS:
        p = os.path.join(work_dir, "mapas", f"{int(mapid)}{ext}")
        if os.path.exists(p):
            return p
    return None


MAGIC = ((b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"RIFF", ".webp"))
FONDO_MAX = 15 * 1024 * 1024
CAJA = [0.0, 0.0, 1.0, 1.0]     # dónde cae la captura sobre el mapa: x, y, ancho y alto, de 0 a 1


def guardar_fondo(work_dir, mapid, data):
    """Guarda una captura (PNG, JPG o WebP) como fondo del mapa. Devuelve su ruta; ValueError si no es una imagen."""
    ext = next((e for m, e in MAGIC if data[:len(m)] == m), None)
    if not ext or (ext == ".webp" and data[8:12] != b"WEBP") or len(data) > FONDO_MAX:
        raise ValueError("no es una imagen PNG, JPG o WebP de menos de 15 MB")
    quitar_fondo(work_dir, mapid, caja=False)
    os.makedirs(os.path.join(work_dir, "mapas"), exist_ok=True)
    p = os.path.join(work_dir, "mapas", f"{int(mapid)}{ext}")
    with open(p, "wb") as fh:
        fh.write(data)
    return p


FONDO_URL = "https://cdn.guildorder.com/static/game-data/wow_forever/maps/{}-explored.webp"


def _bajar(url):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(FONDO_MAX + 1)


def buscar_fondo(work_dir, mapid, fetch=None):
    """Trae el mapa de la zona de guildorder.com (va por número de mapa, con las coordenadas del juego: no hay
    que encajarlo) y lo deja de fondo. ValueError si no lo tienen o no hay red."""
    try:
        data = (fetch or _bajar)(FONDO_URL.format(int(mapid)))
    except Exception as e:
        raise ValueError("no hay mapa de esta zona en guildorder.com (o no hay red)") from e
    p = guardar_fondo(work_dir, mapid, data)
    quitar_caja(work_dir, mapid)
    return p


def quitar_caja(work_dir, mapid):
    try:
        os.remove(os.path.join(work_dir, "mapas", f"{int(mapid)}.json"))
    except OSError:
        pass


def quitar_fondo(work_dir, mapid, caja=True):
    for ext in FONDOS + ((".json",) if caja else ()):
        try:
            os.remove(os.path.join(work_dir, "mapas", f"{int(mapid)}{ext}"))
        except OSError:
            pass


def caja(work_dir, mapid):
    """El encaje de la captura sobre el mapa ([x, y, ancho, alto]); sin guardar, el mapa entero."""
    import json
    try:
        with open(os.path.join(work_dir, "mapas", f"{int(mapid)}.json"), encoding="utf-8") as fh:
            c = [float(v) for v in json.load(fh)]
        return c if len(c) == 4 and c[2] > 0.01 and c[3] > 0.01 else list(CAJA)
    except (OSError, ValueError, TypeError):
        return list(CAJA)


def guardar_caja(work_dir, mapid, c):
    import json
    c = [round(float(v), 5) for v in c]
    if len(c) != 4 or not (0.01 < c[2] < 20 and 0.01 < c[3] < 20 and -20 < c[0] < 20 and -20 < c[1] < 20):
        raise ValueError("encaje fuera de límites")
    os.makedirs(os.path.join(work_dir, "mapas"), exist_ok=True)
    with open(os.path.join(work_dir, "mapas", f"{int(mapid)}.json"), "w", encoding="utf-8") as fh:
        json.dump(c, fh)
    return c


def mapas(work_dir, archive):
    """Los mapas que se pueden editar: donde hay recogidas propias. {"ok", "maps": [{id, name, picks, edited}]}"""
    base = R.load_base(work_dir)
    if not base:
        return {"ok": False, "maps": [], "why": "Falta work/ruta_base.json: la deja el plan al generarse con tus datos del juego."}
    picks, _ = R.read_picks(archive, base["market"])
    names, edits = _map_names(work_dir), R.load_edits(work_dir)
    allowed = set(base["maps"]) if base.get("maps") is not None else None
    rows = [{"id": m, "name": names.get(str(m)) or f"Mapa {m}", "picks": sum(1 for p in ps if p["kind"] == "n"),
             "edited": str(m) in edits}
            for m, ps in picks.items() if allowed is None or m in allowed]
    rows = [r for r in rows if r["picks"]]
    rows.sort(key=lambda r: -r["picks"])
    return {"ok": True, "maps": rows}


# Tramos de la carrera (Carrera.lua, fase 14, entrega 2): lo que da cada parada en las vueltas guardadas. Las mismas
# reglas y constantes que Carrera.Sectors y Carrera.Cursed en el juego.
SEC_NEAR, SEC_MIN, SEC_STOPS = 120, 4, 3


def read_carrera(archive, market, mapid):
    """Las vueltas del circuito de un mapa que hay en el archivo: [{"t", "n", "full", "by": [{i, s, n, c, x, y}]}]."""
    import json
    out = []
    if not archive or not os.path.exists(archive):
        return out
    con = sqlite3.connect(archive, timeout=30)
    try:
        for t, n, full, by in con.execute(
                "SELECT l.t, l.n, l.full, l.by FROM carrera_laps l JOIN markets k ON k.market_id = l.market_id "
                "WHERE k.key = ? AND l.map = ? ORDER BY l.t", (market, int(mapid))):
            out.append({"t": t, "n": n, "full": bool(full), "by": json.loads(by or "[]")})
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return out


def read_gps(archive, market, mapid):
    """Los grandes premios de un mapa que hay en el archivo (tabla carrera_gps), del más antiguo al más reciente:
    [{"t", "secs", "N", "n", "c", "ab", "z", "laps": [{t, secs, n, c, st, dry, sec}]}]."""
    import json
    out = []
    if not archive or not os.path.exists(archive):
        return out
    con = sqlite3.connect(archive, timeout=30)
    try:
        for t, secs, N, n, c, ab, z, laps in con.execute(
                "SELECT g.t, g.secs, g.laps_n, g.n, g.copper, g.ab, g.zone, g.laps FROM carrera_gps g "
                "JOIN markets k ON k.market_id = g.market_id WHERE k.key = ? AND g.map = ? ORDER BY g.t", (market, int(mapid))):
            out.append({"t": t, "secs": secs or 0, "N": N or 0, "n": n or 0, "c": c or 0, "ab": bool(ab), "z": z or 0,
                        "laps": json.loads(laps or "[]")})
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
    return out


def gps_view(gps):
    """Los grandes premios, listos para enseñar: {"n", "records": [{z, N, runs, best}] (el mejor por oro de cada zona
    y número de vueltas, sin los abandonados), "sectors": [{z, laps, rows: [{n, c, secs} de media por vuelta]}] y
    "days": [{day, n, c, secs, laps, gps: [...] }] del más reciente al más antiguo. Las zonas van numeradas por
    orden de aparición (0 = el mapa entero)."""
    import time as _time
    zones = {0: 0}
    for g in gps:
        zones.setdefault(g["z"], len(zones))
    rec, sec, days = {}, {}, {}
    for g in gps:
        z = zones[g["z"]]
        best = max(range(len(g["laps"])), key=lambda k: g["laps"][k].get("c") or 0) if g["laps"] else None
        row = {"t": g["t"], "z": z, "N": g["N"], "n": g["n"], "c": g["c"], "secs": g["secs"], "ab": g["ab"], "best": best,
               "laps": [{"n": l.get("n") or 0, "c": l.get("c") or 0, "secs": l.get("secs") or 0} for l in g["laps"]]}
        day = _time.strftime("%d/%m", _time.localtime(g["t"]))
        d = days.setdefault(day, {"day": day, "t": g["t"], "n": 0, "c": 0, "secs": 0, "laps": 0, "gps": []})
        d["n"], d["c"], d["secs"], d["laps"] = d["n"] + g["n"], d["c"] + g["c"], d["secs"] + g["secs"], d["laps"] + len(g["laps"])
        d["t"] = max(d["t"], g["t"])
        d["gps"].insert(0, row)
        if not g["ab"]:
            r = rec.setdefault((z, g["N"]), {"z": z, "N": g["N"], "runs": 0, "best": None})
            r["runs"] += 1
            if r["best"] is None or g["c"] > r["best"]["c"]:
                r["best"] = row
        for l in g["laps"]:
            if l.get("sec"):
                s = sec.setdefault(z, {"z": z, "laps": 0, "rows": [{"n": 0, "c": 0, "secs": 0} for _ in l["sec"]]})
                s["laps"] += 1
                for k, x in enumerate(l["sec"][:len(s["rows"])]):
                    for f in ("n", "c", "secs"):
                        s["rows"][k][f] += x.get(f) or 0
    for r in rec.values():
        r["best"]["rec"] = True
    for s in sec.values():
        for x in s["rows"]:
            x["n"], x["c"], x["secs"] = round(x["n"] / s["laps"], 2), round(x["c"] / s["laps"]), round(x["secs"] / s["laps"])
    return {"n": len(gps), "zones": len(zones) - 1,
            "records": sorted(rec.values(), key=lambda r: (r["z"], r["N"])),
            "sectors": sorted(sec.values(), key=lambda s: s["z"]),
            "days": sorted(days.values(), key=lambda d: -d["t"])}


def tramos(r, laps):
    """Lo que ha dado cada parada de la vuelta en las vueltas de la carrera: {"laps", "rows": [{i, v = pasos,
    n = plantas, dry = pasos en blanco, c = cobre, avg = plantas por paso}], "mean", "mal" = el grupo maldito o None}.
    Cada paso va a la parada más cercana a su centro (hasta SEC_NEAR yardas); los pasos sin centro (vueltas del
    26/12) no se pueden situar y se saltan."""
    gs, w, h = r["groups"], r["w"], r["h"]
    rows = {i: {"i": i, "v": 0, "n": 0, "dry": 0, "c": 0, "avg": 0.0} for i in r["lap"]["seq"]}
    used = 0
    for l in laps or []:
        hit = False
        for b in l.get("by") or []:
            if b.get("x") is None or b.get("y") is None:
                continue
            best, near = None, None
            for i in rows:
                yd = (((b["x"] - gs[i]["x"]) * w) ** 2 + ((b["y"] - gs[i]["y"]) * h) ** 2) ** 0.5
                if yd <= SEC_NEAR and (near is None or yd < near):
                    best, near = rows[i], yd
            if best:
                hit = True
                best["v"] += 1
                best["n"] += b.get("n") or 0
                best["c"] += b.get("c") or 0
                best["dry"] += 0 if b.get("n") else 1
        used += 1 if hit else 0
    for s in rows.values():
        s["avg"] = round(s["n"] / s["v"], 2) if s["v"] else 0.0
    ok = [s for s in rows.values() if s["v"] >= SEC_MIN]
    mean = sum(s["n"] / s["v"] for s in ok) / len(ok) if ok else 0.0
    mal = None
    if len(ok) >= SEC_STOPS:
        worst = min(ok, key=lambda s: (s["n"] / s["v"], -s["dry"]))
        if worst["n"] / worst["v"] < mean:
            mal = worst["i"]
    return {"laps": used, "rows": list(rows.values()), "mean": round(mean, 2), "mal": mal, "min": SEC_MIN}


OBS_SHOWN = 60                  # observaciones que se enseñan en el editor (las últimas)


def _view(mapid, r, edits, names, has_fondo):
    lap = r["lap"]
    pos = {g: k for k, g in enumerate(lap["seq"])}
    groups = []
    for i, g in enumerate(r["groups"]):
        own = g["src"] != "gm"
        if not own and not g.get("rare") and g["kind"] == "n" and not g.get("inc"):
            # los que vienen solo de GatherMate2: lo justo para pintarlos y poder incluirlos
            groups.append({"i": i, "x": g["x"], "y": g["y"], "ox": g["ox"], "oy": g["oy"], "gm": True,
                           "v": int(round(g["value"] or 0)), "off": bool(g.get("off")), "prof": g.get("prof"),
                           "items": [{"id": it, "name": names.get(it) or f"objeto {it}"} for it in g["items"]]})
            continue
        lo, hi = R.resp_range(g)
        groups.append({"i": i, "x": g["x"], "y": g["y"], "ox": g["ox"], "oy": g["oy"], "kind": g["kind"],
                       "prof": g.get("prof"), "src": g["src"], "v": int(round(g["value"] or 0)), "r0": lo, "r": hi,
                       "medida": bool(g.get("respawn_own")), "shape": g.get("shape"), "rad": int(round(g.get("rad") or R.RAD_MIN)),
                       "n": g.get("n") or 1, "own": g["own"], "passes": g.get("passes") or 0,
                       "off": bool(g.get("off")), "inc": bool(g.get("inc")), "rare": bool(g.get("rare")),
                       "moved": bool(g.get("moved")), "pos": pos.get(i), "b": i in pos and pos[i] >= lap["nA"],
                       "items": [{"id": it, "name": names.get(it) or f"objeto {it}"} for it in g["items"]],
                       "mem": [list(m) for m in g.get("mem") or []],
                       "nodes": [{"ids": n["ids"], "pts": [list(p) for p in n["pts"]], "own": n["own"], "passes": n["passes"],
                                  "v": int(round(n["value"] or 0)), "lk": n.get("lk")} for n in g.get("nodes") or []]})
    gs = r["groups"]
    links = [{"manual": l["manual"], "pts": [list(gs[a]["nodes"][b]["pts"][0]) for a, b in l["nodes"]],
              "pairs": [{k: c[k] for k in ("n", "both", "p")} for c in l["pairs"]]} for l in r.get("links") or []]
    # los pares que aún no se pueden decidir, con sus números: dónde hace falta mirar más
    dudas = [{"pts": [list(gs[c[k][0]]["nodes"][c[k][1]]["pts"][0]) for k in ("a", "b")], "n": c["n"], "both": c["both"], "p": c["p"]}
             for c in r.get("link_cands") or [] if not c["linked"] and not c["both"] and c["n"] >= 3]
    # la vuelta de cada planta (la que usa /oro gp planta …), para verla y quitarle paradas
    plants = [{"item": it, "name": names.get(it) or f"objeto {it}", "seq": t["seq"], "off": t.get("off") or [], "yards": t["yards"],
               "secs": t["secs"], "via": {str(k): v for k, v in t["via"].items()}}
              for it, t in sorted((lap.get("plant") or {}).items(), key=lambda kv: -len(kv[1]["seq"]))]
    return {"map": mapid, "links": links, "dudas": dudas[:30], "params": r.get("params") or {}, "plants": plants,
            "sweep": {"yards": lap.get("sweep_yards"), "secs": lap.get("sweep_secs"), "pts": {str(k): list(v) for k, v in (lap.get("sweep") or {}).items()}}, "w": r["w"], "h": r["h"], "sized": r["sized"], "groups": groups,
            "lap": {k: lap[k] for k in ("seq", "nA", "n", "yards", "secs", "gph", "resp", "base", "plan", "ajuste", "manual", "plants", "nodes") if k in lap},
            "via": {str(k): v for k, v in lap["via"].items()}, "edits": edits, "stale": r["stale"], "fondo": has_fondo,
            "speed": R.SPEED, "handle": R.HANDLE}


def mapa(work_dir, archive, mapid, edits=None):
    """Lo que pinta el editor de un mapa. `edits`: ediciones a probar en vez de las guardadas."""
    base = R.load_base(work_dir)
    if not base:
        raise ValueError("falta work/ruta_base.json (se genera con el plan)")
    mapid = int(mapid)
    picks, sizes = R.read_picks(archive, base["market"])
    e = R.clean_edits(edits) if edits is not None else R.clean_edits(R.load_edits(work_dir).get(str(mapid)))
    obs = R.read_obs(archive, base["market"])
    ruta = R.from_base(base, picks, sizes, {str(mapid): e}, {mapid}, obs, R.read_paths(archive, base["market"]))
    r = ruta.get(mapid)
    if not r:
        raise ValueError(f"sin datos del mapa {mapid}")
    ids = {it for g in r["groups"] for it in g["items"]}
    f = fondo(work_dir, mapid)
    v = _view(mapid, r, e, _names(archive, ids), bool(f))
    v["caja"], v["fondo_v"] = caja(work_dir, mapid), int(os.path.getmtime(f)) if f else 0
    v["name"] = _map_names(work_dir).get(str(mapid)) or f"Mapa {mapid}"
    # lo observado (lo último, ya corregido) para repasarlo y corregirlo a mano; `man` = tocado a mano
    seen = R.edit_obs(obs.get(mapid), e.get("obs"))
    v["obs"] = [{k: o.get(k) for k in ("t", "x", "y", "s", "w", "id", "o", "man")} for o in seen[-OBS_SHOWN:]][::-1]
    v["obs_n"] = len(seen)
    v["limits"] = {k: list(lim) for k, lim in R.PARAM_LIMITS.items()}
    v["tramos"] = tramos(r, read_carrera(archive, base["market"], mapid))
    sp = os.path.join(work_dir, "mapas", f"{mapid}_suelo.png")      # el suelo según PathLab (oroboros_pathlab.py)
    v["suelo"] = int(os.path.getmtime(sp)) if os.path.exists(sp) else 0
    v["medidos"] = len(R.read_paths(archive, base["market"]).get(mapid, []))
    v["gps"] = gps_view(read_gps(archive, base["market"], mapid))
    return v


def pathlab(work_dir, archive, mapid, wow_dir, farmeo_path=None, runner=None):
    """Importa de PathLab (instalado en el juego) los caminos a pie entre las paradas del mapa y la imagen del suelo,
    y rehace la ruta. Devuelve la vista del mapa con `pathlab`: lo que ha salido."""
    if not wow_dir:
        raise ValueError("el panel no sabe dónde está el juego (arráncalo con --find)")
    if runner is None:
        import oroboros_pathlab
        runner = oroboros_pathlab.run
    res = runner(work_dir, wow_dir, int(mapid), log=lambda *a: None)
    if res.get("why"):
        raise ValueError(res["why"])
    v = guardar(work_dir, archive, mapid, R.load_edits(work_dir).get(str(int(mapid))), farmeo_path)
    v["pathlab"] = {k: res.get(k) for k in ("pairs", "ok", "none", "stops", "suelo")}
    return v


def guardar(work_dir, archive, mapid, edits, farmeo_path=None):
    """Guarda las ediciones de un mapa, rehace la ruta de todos y la escribe en Farmeo.lua. Devuelve la vista del
    mapa con `juego`: si Farmeo.lua quedó al día."""
    import oroboros_farm
    base = R.load_base(work_dir)
    if not base:
        raise ValueError("falta work/ruta_base.json (se genera con el plan)")
    all_ = R.save_edits(work_dir, mapid, edits)
    done = False
    if farmeo_path:
        picks, sizes = R.read_picks(archive, base["market"])
        done = oroboros_farm.patch_ruta(farmeo_path, R.from_base(base, picks, sizes, all_, None, R.read_obs(archive, base["market"]),
                                                                     R.read_paths(archive, base["market"])))
    v = mapa(work_dir, archive, mapid)
    v["juego"] = done
    return v
