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
    return {"map": mapid, "links": links, "dudas": dudas[:30], "params": r.get("params") or {},
            "sweep": {"yards": lap.get("sweep_yards"), "secs": lap.get("sweep_secs"), "pts": {str(k): list(v) for k, v in (lap.get("sweep") or {}).items()}}, "w": r["w"], "h": r["h"], "sized": r["sized"], "groups": groups,
            "lap": {k: lap[k] for k in ("seq", "nA", "n", "yards", "secs", "gph", "resp", "base", "plan", "ajuste", "manual")},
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
    ruta = R.from_base(base, picks, sizes, {str(mapid): e}, {mapid}, obs)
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
        done = oroboros_farm.patch_ruta(farmeo_path, R.from_base(base, picks, sizes, all_, None, R.read_obs(archive, base["market"])))
    v = mapa(work_dir, archive, mapid)
    v["juego"] = done
    return v
