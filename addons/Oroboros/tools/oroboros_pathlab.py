#!/usr/bin/env python3
"""
Oroboros: caminos a pie con PathLab, fuera del juego (docs/farmeo.md, «PathLab fuera del juego»).

PathLab (addon aparte, instalado en el juego) lleva la malla de por dónde se puede andar. Aquí se carga tal cual
desde la carpeta del juego en un Lua 5.1 (lupa) con una API de WoW de mentira (tools/pathlab_harness.lua) y se le
pregunta, con su propia función pública `PathlabAPI.FindWorldPath`, el camino a pie entre las paradas de un mapa.
Lo que contesta se guarda en la tabla `farm_paths` del archivo, la misma que llena `/oro ruta medir` en el juego:
el planificador (oroboros_ruta.py, `real`) ya ordena la vuelta con esas yardas y pinta los tramos por donde se pasa.
No se copia nada de PathLab al repositorio ni se toca el juego.

Para pasar del mapa (0 a 1) al mundo (yardas, x norte, y oeste) hace falta la caja del mapa. Se saca casando tus
recogidas con los puntos de aparición de AzerothCore (`gameobject.sql`, que se descarga una vez).

Uso:
  python oroboros_pathlab.py --find "F:/World of Warcraft/_forever_" --map 1423
  python oroboros_pathlab.py --find "F:/World of Warcraft/_forever_" --map 1423 --todo     # repite lo ya medido
"""
import argparse
import collections
import json
import math
import os
import re
import sqlite3
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import azerothcore as AC        # noqa: E402
import oroboros_ruta as R       # noqa: E402

NEAR = 6            # vecinas de cada parada a las que se mide el camino (lo mismo que RutaMedir.lua)
MAX_PTS = 10        # puntos intermedios que se guardan de cada camino
BOX_BIN = 8         # yardas: tamaño de la casilla con que se vota la caja del mapa
BOX_MATCH = 15      # yardas: una recogida casa con un punto de aparición si cae así de cerca
BOX_MIN = 4         # recogidas casadas que hacen falta para dar la caja por buena
GROUND_CELL = 6     # yardas por casilla de la imagen del suelo
ASK_SECONDS = 60    # lo que se espera como mucho la respuesta de un tramo
GAMEOBJECT_URL = AC.BASE_URL + "gameobject.sql"


# ----------------------------------------------------------------------
# La caja del mapa
# ----------------------------------------------------------------------
def load_spawns(path):
    """{(continente, objeto): [(x, y) del mundo]} de gameobject.sql de AzerothCore."""
    out = collections.defaultdict(list)
    for i, m, x, y in AC.read_dump(path, ["id", "map", "position_x", "position_y"]):
        out[(int(m), int(i))].append((float(x), float(y)))
    return out


def fit_box(picks, spawns, w, h):
    """La caja de un mapa: {"inst", "top", "left", "w", "h", "n", "err"} o None. picks: [(objeto, x, y)] con x, y de
    0 a 1; spawns: load_spawns. El mundo es x = top − y·h (norte), y = left − x·w (oeste). Cada pareja recogida–punto
    de aparición vota la esquina que la haría casar; gana la más votada y se afina con la media de las que casan."""
    best = None
    for inst in sorted({k[0] for k in spawns}):
        mine = [(i, x, y) for i, x, y in picks if spawns.get((inst, i))]
        if len(mine) < BOX_MIN:
            continue
        votes = collections.Counter()
        for i, x, y in mine:
            seen = set()
            for wx, wy in spawns[(inst, i)]:
                kt, kl = round((wx + y * h) / BOX_BIN), round((wy + x * w) / BOX_BIN)
                seen.update((kt + a, kl + b) for a in (-1, 0, 1) for b in (-1, 0, 1))
            votes.update(seen)
        (kt, kl), _ = votes.most_common(1)[0]
        top, left, rs = kt * BOX_BIN, kl * BOX_BIN, []
        for _ in range(4):
            rs = []
            for i, x, y in mine:
                wx, wy = top - y * h, left - x * w
                d, s = min((math.hypot(a - wx, b - wy), (a, b)) for a, b in spawns[(inst, i)])
                if d < BOX_MATCH:
                    rs.append((s[0] + y * h, s[1] + x * w, d))
            if len(rs) < BOX_MIN:
                break
            top, left = sum(r[0] for r in rs) / len(rs), sum(r[1] for r in rs) / len(rs)
        if len(rs) >= BOX_MIN and (best is None or len(rs) > best["n"]):
            best = {"inst": inst, "top": round(top, 1), "left": round(left, 1), "w": w, "h": h, "n": len(rs),
                    "err": round(sum(r[2] for r in rs) / len(rs), 1)}
    return best


def to_world(box, x, y):
    return box["top"] - y * box["h"], box["left"] - x * box["w"]


def to_map(box, wx, wy):
    return (box["left"] - wy) / box["w"], (box["top"] - wx) / box["h"]


def thin(pts, keep=MAX_PTS):
    """Los puntos intermedios que mejor guardan la forma de un camino (sin los extremos), `keep` como mucho: se va
    quitando el que menos se aparta de la recta entre sus vecinos."""
    pts = [tuple(p) for p in pts]
    def off(a, p, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        if n == 0:
            return math.hypot(p[0] - a[0], p[1] - a[1])
        return abs(dx * (a[1] - p[1]) - dy * (a[0] - p[0])) / n
    while len(pts) > keep + 2:
        k = min(range(1, len(pts) - 1), key=lambda i: off(pts[i - 1], pts[i], pts[i + 1]))
        del pts[k]
    return pts[1:-1]


# ----------------------------------------------------------------------
# PathLab en un Lua de fuera
# ----------------------------------------------------------------------
def find_addon(wow_dir):
    p = os.path.join(wow_dir, "Interface", "AddOns", "Pathlab")
    return p if os.path.exists(os.path.join(p, "Pathlab.toc")) else None


class Pathlab:
    """El addon PathLab cargado fuera del juego. `continents`: los continentes cuyos mapas se cargan (0 Reinos del
    Este, 1 Kalimdor); los archivos de datos de los demás se saltan."""

    def __init__(self, addon_dir, continents=(0,)):
        from lupa import lua51
        self.L = L = lua51.LuaRuntime(unpack_returned_tuples=True, encoding="latin-1")
        def unzip(text, method=None):
            raw = text.encode("latin-1")
            for bits in (15, -15, 31):
                try:
                    return zlib.decompress(raw, bits).decode("latin-1")
                except zlib.error:
                    pass
            raise ValueError("zlib")
        g = L.globals()
        g.PY_UNZ = unzip
        with open(os.path.join(HERE, "pathlab_harness.lua"), encoding="utf-8") as fh:
            L.execute(fh.read().encode("utf-8").decode("latin-1"))
        L.execute("C_EncodingUtil = { DecompressString = function(t, m) return PY_UNZ(t, m) end }; "
                  "Enum = { CompressionMethod = { Zlib = 1, Deflate = 0, Gzip = 2 } }")
        keep = {str(c) for c in continents}
        with open(os.path.join(addon_dir, "Pathlab.toc"), encoding="utf-8") as fh:
            toc = [l.strip() for l in fh if l.strip() and not l.startswith("#")]
        for f in toc:
            f = f.replace("\\", "/")
            if f.lower().endswith(".xml"):
                with open(os.path.join(addon_dir, f), encoding="utf-8") as fh:
                    xml = fh.read()
                for s in re.findall(r'Script file="([^"]+)"', xml):
                    m = re.search(r"(\d+)(?:_\d+)?\.lua$", s)       # Tiles0_3.lua: continente 0; Build.lua: común
                    if m and m.group(1) not in keep:
                        continue
                    g.LOADF(os.path.join(addon_dir, os.path.dirname(f), s))
            else:
                g.LOADF(os.path.join(addon_dir, f))
        if g.PathlabAPI is None or g.PathlabAPI.FindWorldPath is None:
            raise RuntimeError("esta versión de PathLab no tiene PathlabAPI.FindWorldPath")
        for ev, arg in (("ADDON_LOADED", "Pathlab"), ("PLAYER_LOGIN", None), ("PLAYER_ENTERING_WORLD", None)):
            try:
                g.FIRE(ev, arg)
            except Exception:
                pass
        self._wrap = L.eval("function(f) return function(p, w) f(p, w) end end")

    def path(self, inst, a, b):
        """El camino a pie de a a b (yardas del mundo): (yardas, [(x, y), …]) o (None, por qué)."""
        out = []
        ok, why = self.L.globals().PathlabAPI.FindWorldPath(inst, a[0], a[1], b[0], b[1],
                                                            self._wrap(lambda p, w=None: out.append((p, w)))), None
        if isinstance(ok, tuple):
            ok, why = ok[0], ok[1]
        if not ok:
            return None, str(why or "PathLab no acepta la pregunta")
        t0, tick = time.time(), self.L.globals().TICK
        while not out and time.time() - t0 < ASK_SECONDS:
            tick(0.02)
        if not out:
            return None, "sin respuesta"
        p, why = out[0]
        if p is None:
            return None, str(why)
        return float(p.length), [(float(q.x), float(q.y)) for q in p.points.values()]


    def ground(self, box, cell=None):
        """El suelo del mapa según la malla: filas de "0" (sin suelo), "1" (tierra) y "2" (agua), de arriba abajo,
        con casillas de `cell` yardas. None si no hay datos de ese continente."""
        cell = cell or GROUND_CELL
        nx, ny = max(1, int(round(box["w"] / cell))), max(1, int(round(box["h"] / cell)))
        rows = self.L.globals().GROUND(box["inst"], box["top"], box["left"], box["w"], box["h"], nx, ny)
        if rows is None or not rows.n:
            return None
        return [rows[k + 1] for k in range(ny)]


# ----------------------------------------------------------------------
# El suelo como imagen, para pintarlo sobre el mapa del panel
# ----------------------------------------------------------------------
GROUND_COLORS = {"0": (255, 75, 58, 120), "1": (0, 0, 0, 0), "2": (74, 140, 255, 95)}     # sin suelo, tierra, agua


def ground_png(rows):
    """Las filas de `Pathlab.ground` como PNG: rojo donde no hay suelo, azul el agua, transparente la tierra."""
    import struct
    w, h = len(rows[0]), len(rows)
    pal = {k: bytes(v) for k, v in GROUND_COLORS.items()}
    raw = b"".join(b"\x00" + b"".join(pal.get(ch, pal["0"]) for ch in row) for row in rows)
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ground_path(work_dir, mapid):
    return os.path.join(work_dir, "mapas", f"{int(mapid)}_suelo.png")


def ground_stats(rows):
    n = sum(len(r) for r in rows) or 1
    return {k: round(sum(r.count(ch) for r in rows) / n, 3) for k, ch in (("nada", "0"), ("tierra", "1"), ("agua", "2"))}


# ----------------------------------------------------------------------
# Medir un mapa
# ----------------------------------------------------------------------
def pairs(groups, stops, w, h, near=NEAR):
    """Las parejas de paradas a medir: cada una con sus `near` vecinas más cercanas, sin repetir."""
    out, seen = [], set()
    for i in stops:
        for j in sorted((k for k in stops if k != i), key=lambda k: R.dist(groups[i], groups[k], w, h))[:near]:
            if (i, j) not in seen and (j, i) not in seen:
                seen.add((i, j))
                out.append((i, j))
    return out


def plant_stops(groups, stops):
    """Las paradas de cada planta que tendrá su propia vuelta (oroboros_ruta.PLANT_MIN): [[paradas], …]."""
    by = collections.defaultdict(list)
    for i in stops:
        for it in set(groups[i].get("items") or []):
            by[it].append(i)
    return [st for _, st in sorted(by.items()) if R.PLANT_MIN <= len(st) < len(stops)]


def measure(groups, stops, box, ask, done=(), log=None, subsets=()):
    """Pregunta cada pareja a `ask(inst, a, b)` y devuelve las filas para farm_paths: [{"ax", "ay", "bx", "by",
    "yards", "pts"}]. Cada pareja, en los dos sentidos. `done`: tramos ya medidos {(ax, ay, bx, by)}, que no se
    repiten. Sin camino: yards = -1.
    `subsets`: grupos de paradas (las de una planta) que se miden además entre sí, para que su vuelta no tenga que
    encadenar tramos pasando por paradas que no son suyas."""
    rows, r4, done = [], lambda v: round(v, 4), set(done)
    todo = pairs(groups, stops, box["w"], box["h"])
    for st in subsets:
        todo += pairs(groups, st, box["w"], box["h"])
    for i, j in todo + [(j, i) for i, j in todo]:      # los dos sentidos: de un cortado se baja, no se sube
        a, b = groups[i], groups[j]
        key = (r4(a["x"]), r4(a["y"]), r4(b["x"]), r4(b["y"]))
        if key in done:
            continue
        done.add(key)
        yards, pts = ask(box["inst"], to_world(box, a["x"], a["y"]), to_world(box, b["x"], b["y"]))
        row = {"ax": key[0], "ay": key[1], "bx": key[2], "by": key[3], "yards": -1, "pts": []}
        if yards is not None:
            row["yards"] = int(round(yards))
            row["pts"] = [[r4(x), r4(y)] for x, y in (to_map(box, *p) for p in thin(pts))]
        elif log:
            log(f"  sin camino de {key[:2]} a {key[2:]}: {pts}")
        rows.append(row)
    return rows


def save(archive, market, mapid, rows, now=None):
    con = sqlite3.connect(archive, timeout=60)
    try:
        mid = con.execute("SELECT market_id FROM markets WHERE key = ?", (market,)).fetchone()[0]
        for r in rows:
            con.execute("INSERT OR REPLACE INTO farm_paths (market_id, map, ax, ay, bx, by, yards, pts, t) VALUES (?,?,?,?,?,?,?,?,?)",
                        (mid, mapid, r["ax"], r["ay"], r["bx"], r["by"], r["yards"], json.dumps(r["pts"]), int(now or time.time())))
        con.commit()
    finally:
        con.close()


def node_picks(archive, market, mapid):
    con = sqlite3.connect(archive)
    try:
        return con.execute("SELECT p.id, p.x, p.y FROM farm_picks p JOIN markets k ON k.market_id = p.market_id "
                           "WHERE k.key = ? AND p.map = ? AND p.kind = 'n'", (market, mapid)).fetchall()
    finally:
        con.close()


def run(work_dir, wow_dir, mapid, redo=False, log=print, only_ground=False):
    """Mide el mapa entero. Devuelve {"box", "pairs", "ok", "none", "why"}."""
    archive = os.path.join(work_dir, "archivo.sqlite")
    base = R.load_base(work_dir)
    if not base:
        return {"why": "falta work/ruta_base.json (se genera con el plan)"}
    addon = find_addon(wow_dir)
    if not addon:
        return {"why": "PathLab no está instalado en " + wow_dir}
    gobj = os.path.join(work_dir, "fuentes", "azerothcore", "gameobject.sql")
    if not os.path.exists(gobj):
        import urllib.request
        log("Descargando gameobject.sql de AzerothCore (10 MB, una vez)…")
        os.makedirs(os.path.dirname(gobj), exist_ok=True)
        req = urllib.request.Request(GAMEOBJECT_URL, headers={"User-Agent": "oroboros-addon"})
        with urllib.request.urlopen(req, timeout=120) as r, open(gobj, "wb") as fh:
            fh.write(r.read())
    picks, sizes = R.read_picks(archive, base["market"])
    size = sizes.get(mapid)
    if not size:
        return {"why": f"no sé el tamaño del mapa {mapid}: entra en él con el addon cargado"}
    box = fit_box(node_picks(archive, base["market"], mapid), load_spawns(gobj), size["w"], size["h"])
    if not box:
        return {"why": f"no he podido situar el mapa {mapid} en el mundo: hacen falta {BOX_MIN} recogidas de plantas o vetas"}
    log(f"Mapa {mapid}: continente {box['inst']}, esquina ({box['top']}, {box['left']}), {box['n']} recogidas casan a {box['err']} yardas")
    edits = {str(mapid): R.clean_edits(R.load_edits(work_dir).get(str(mapid)))}
    r = R.from_base(base, picks, sizes, edits, {mapid}, R.read_obs(archive, base["market"]), {})[mapid]
    stops = [i for i, g in enumerate(r["groups"]) if R.in_lap(g)]
    done = set() if redo else {(p["ax"], p["ay"], p["bx"], p["by"]) for p in R.read_paths(archive, base["market"]).get(mapid, [])}
    log(f"Cargando PathLab ({len(stops)} paradas)…")
    lab = Pathlab(addon, (box["inst"],))
    suelo = None
    try:
        g = lab.ground(box)
        if g:
            os.makedirs(os.path.dirname(ground_path(work_dir, mapid)), exist_ok=True)
            with open(ground_path(work_dir, mapid), "wb") as fh:
                fh.write(ground_png(g))
            suelo = ground_stats(g)
            log(f"Suelo: {suelo['tierra']:.0%} tierra, {suelo['agua']:.0%} agua, {suelo['nada']:.0%} sin paso")
    except Exception as e:      # la imagen es un extra: sin ella, lo medido vale igual
        log(f"No he podido sacar el suelo: {e}")
    rows = [] if only_ground else measure(r["groups"], stops, box, lab.path, done, log, plant_stops(r["groups"], stops))
    save(archive, base["market"], mapid, rows)
    ok = [x for x in rows if x["yards"] >= 0]
    return {"box": box, "pairs": len(rows), "ok": len(ok), "none": len(rows) - len(ok), "stops": len(stops), "suelo": suelo}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--find", required=True, help="carpeta de WoW Forever (la que tiene Interface/AddOns)")
    ap.add_argument("--map", type=int, required=True, help="número del mapa (1423 = Tierras de la Peste del Este)")
    ap.add_argument("--work", default=os.path.normpath(os.path.join(HERE, "..", "work")))
    ap.add_argument("--todo", action="store_true", help="repite también los tramos ya medidos")
    ap.add_argument("--suelo", action="store_true", help="solo la imagen del suelo (por dónde no se pasa), sin medir tramos")
    a = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    res = run(a.work, a.find, a.map, a.todo, only_ground=a.suelo)
    if res.get("why"):
        print("No se ha medido:", res["why"])
        return 1
    print(f"Medidos {res['pairs']} tramos entre {res['stops']} paradas: {res['ok']} con camino a pie, {res['none']} sin él.")
    print("Rehaz la ruta (reinicia el panel o guarda en la pestaña Mapas) para que la vuelta los use.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
