"""
Oroboros: archivo permanente de precios (docs/modelo-y-seguimiento.md, fase 1).

Única fuente de verdad de los precios, normalizada:
  markets       un mercado, una fila
  items         un producto, una fila (nombre, calidad, pila… y primera/última vez visto)
  scans         un escaneo, una fila (mercado, hora, completo o no)
  observations  escaneo × producto: min, mv, total, baratas, baratas con el umbral anterior
  daily         producto × día, para siempre (observaciones > histórico del juego > Auctionator)
  weekly_band   producto × semana ISO × franja: sumas de lo desaparecido, para siempre
  meta          versión del esquema

El addon guarda los últimos 12 escaneos en `OroborosDB.markets[mk].scans` como
`{t = epoch, data = "id,min,mv,qty,b,bp;..."}`; `append_scans` los añade aquí.
"""
import os
import shutil
import sqlite3

SCHEMA_VERSION = 2
KEEP_DAYS = 56          # escaneos en bruto: 8 semanas

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS markets (market_id INTEGER PRIMARY KEY, key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS items (
    item_id INTEGER PRIMARY KEY, name TEXT, quality INTEGER, stack INTEGER, commodity INTEGER,
    ilvl INTEGER, vendor_sell INTEGER, vendor_buy REAL, first_seen INTEGER, last_seen INTEGER);
CREATE TABLE IF NOT EXISTS scans (
    scan_id INTEGER PRIMARY KEY, market_id INTEGER, t INTEGER, kind TEXT, n_items INTEGER,
    UNIQUE (market_id, t));
CREATE TABLE IF NOT EXISTS observations (
    scan_id INTEGER, item_id INTEGER,
    min REAL, mv REAL,          -- vacíos si el objeto se agotó
    qty INTEGER,                -- total publicado
    cheap INTEGER,              -- unidades a <= mínimo de este escaneo x 1,25
    cheap_prev INTEGER,         -- unidades a <= umbral barato del escaneo anterior
    PRIMARY KEY (scan_id, item_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS observations_item ON observations (item_id);
CREATE TABLE IF NOT EXISTS daily (
    market_id INTEGER, item_id INTEGER, day TEXT,
    min_low REAL, min_high REAL, mv REAL, qty_max INTEGER,
    src TEXT,                   -- api (API de Blizzard) > obs (archivo) > oro (histórico del juego) > atr (Auctionator)
    t INTEGER,                  -- hora del último dato del día, si se conoce
    PRIMARY KEY (market_id, item_id, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS farm_mobs (          -- farmeo medido en el juego: totales por criatura y subzona
    market_id INTEGER, npc INTEGER, sub TEXT, zone TEXT, map INTEGER,
    kills INTEGER, copper INTEGER, secs INTEGER, items TEXT,      -- items: JSON {itemID: cantidad}
    span INTEGER,               -- tiempo de sesión: también descansos y movimientos (desde el 28/11)
    PRIMARY KEY (market_id, npc, sub)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS farm_gather (
    market_id INTEGER, sub TEXT, zone TEXT, map INTEGER, nodes INTEGER, items TEXT,
    secs INTEGER,               -- tiempo activo recogiendo (desde el 28/11)
    span INTEGER,               -- tiempo de sesión (desde el 28/11)
    PRIMARY KEY (market_id, sub)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS farm_visits (        -- visitas a una zona, con entrada y salida (desde el 16/12)
    market_id INTEGER, char TEXT, t0 INTEGER, zone TEXT, t1 INTEGER, map INTEGER,
    secs INTEGER, kills INTEGER, nodes INTEGER,
    subs TEXT,                  -- JSON {subzona: {secs, kills, nodes, copper, mobs: {npc: {kills, copper, items}}, items}}
    PRIMARY KEY (market_id, char, t0, zone)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS farm_npcs (npc INTEGER PRIMARY KEY, name TEXT, lvl INTEGER, cls TEXT);
CREATE TABLE IF NOT EXISTS farm_picks (         -- dónde y cuándo se recogió cada nodo o se saqueó cada criatura (21/12)
    market_id INTEGER, char TEXT, t INTEGER, map INTEGER, x REAL, y REAL,     -- x, y: de 0 a 1 dentro del mapa
    kind TEXT,                  -- 'n' nodo, 'k' criatura
    id INTEGER,                 -- objeto del juego o criatura
    copper INTEGER, items TEXT, -- items: JSON {itemID: cantidad}
    PRIMARY KEY (market_id, char, t, kind, id, x, y)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS farm_obs (           -- lo que se ve en cada punto de un nodo, se recoja o no (25/12)
    market_id INTEGER, char TEXT, t INTEGER, map INTEGER, x REAL, y REAL,
    s TEXT,                     -- 'h' hay algo, 'v' vacío, 'o' se la llevó otro, 'a' ha salido
    w TEXT,                     -- cómo se supo: 'm' minimapa, 'p' al pasar, 'b' botón, 'd' deducido
    id INTEGER,                 -- la planta del nodo, si se sabe
    o INTEGER,                  -- 1 si fue durante una observación (/oro ruta observar)
    PRIMARY KEY (market_id, char, t, x, y, s)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS farm_paths (         -- camino real a pie entre dos paradas, medido con PathLab (RutaMedir.lua, 29/12)
    market_id INTEGER, map INTEGER, ax REAL, ay REAL, bx REAL, by REAL,   -- los dos extremos, de 0 a 1 dentro del mapa
    yards INTEGER,              -- yardas del camino; -1 si PathLab no encuentra camino a pie
    pts TEXT,                   -- JSON [[x, y], …]: unos pocos puntos intermedios del camino
    t INTEGER,
    PRIMARY KEY (market_id, map, ax, ay, bx, by)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS carrera_laps (       -- vueltas de los circuitos (Carrera.lua, fase 14): para el mapa por tramos
    market_id INTEGER, map INTEGER, t INTEGER, secs INTEGER, stops INTEGER, n INTEGER, copper INTEGER, dry INTEGER,
    full INTEGER,               -- 1 si vuelve a la salida (la que puntúa)
    by TEXT,                    -- JSON [{i, s, n, c, x, y}]: el paso por cada parada, en orden
    PRIMARY KEY (market_id, map, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS weekly_band (
    market_id INTEGER, item_id INTEGER, week TEXT, band INTEGER,
    gone_total REAL, gone_cheap REAL, hours REAL, n INTEGER, days INTEGER,
    price_med REAL, price_sum REAL, price_n INTEGER,
    PRIMARY KEY (market_id, item_id, week, band)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS misfiled (          -- escaneos que el juego guardó en otro mercado (29/11)
    market TEXT, t INTEGER, moved_to TEXT, score REAL, PRIMARY KEY (market, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trades (            -- copia del libro del juego, para siempre (oroboros_auditoria.py)
    t INTEGER, char TEXT, op TEXT, item_id INTEGER, qty REAL, unit REAL, total REAL, src TEXT);
CREATE INDEX IF NOT EXISTS trades_t ON trades (t);
CREATE TABLE IF NOT EXISTS plans (             -- lo que pedía cada plan (oroboros_auditoria.py)
    t INTEGER PRIMARY KEY, known_t INTEGER,    -- known_t: hasta cuándo conocía tus compras
    asks TEXT);                                -- JSON {items, props}
CREATE TABLE IF NOT EXISTS news (              -- avisos de Blizzard sobre Forever (oroboros_noticias.py)
    guid TEXT, title TEXT, t INTEGER, link TEXT, text TEXT, region TEXT, mark INTEGER,
    PRIMARY KEY (guid, title)) WITHOUT ROWID;
"""


# ----------------------------------------------------------------------
# Apertura y migración
# ----------------------------------------------------------------------
def _is_v1(path):
    if not os.path.exists(path):
        return False
    con = sqlite3.connect(path, timeout=30)   # el panel y la descarga pueden coincidir
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(scans)")]
        return "market" in cols and "item_id" in cols
    finally:
        con.close()


def open_archive(path):
    """Abre (o crea) el archivo con el esquema 2. Si es la tabla plana del 19/11, la migra
    dentro de una transacción y deja una copia `<archivo>.bak`."""
    migrate = _is_v1(path)
    if migrate:
        shutil.copy(path, path + ".bak")
    con = sqlite3.connect(path, timeout=30)   # el panel y la descarga pueden coincidir
    if migrate:
        with con:
            con.execute("ALTER TABLE scans RENAME TO scans_v1")
            con.executescript(SCHEMA)
            for mk in [r[0] for r in con.execute("SELECT DISTINCT market FROM scans_v1")]:
                market_id(con, mk)
            con.execute("""INSERT INTO scans (market_id, t, kind, n_items)
                SELECT m.market_id, v.t, 'full', COUNT(*) FROM scans_v1 v JOIN markets m ON m.key = v.market
                GROUP BY m.market_id, v.t""")
            con.execute("""INSERT INTO observations
                SELECT s.scan_id, v.item_id, v.min, v.mv, v.qty, v.cheap, v.cheap_prev
                FROM scans_v1 v JOIN markets m ON m.key = v.market JOIN scans s ON s.market_id = m.market_id AND s.t = v.t""")
            con.execute("DROP TABLE scans_v1")
            con.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
    else:
        con.executescript(SCHEMA)
        con.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
        con.commit()
    for table, cols in (("farm_gather", ("secs", "span")), ("farm_mobs", ("span",))):   # archivo anterior al 28/11
        have = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        for col in cols:
            if col not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} INTEGER")
    con.commit()
    return con


def market_id(con, key):
    con.execute("INSERT OR IGNORE INTO markets (key) VALUES (?)", (key,))
    return con.execute("SELECT market_id FROM markets WHERE key=?", (key,)).fetchone()[0]


# ----------------------------------------------------------------------
# Escaneos y productos
# ----------------------------------------------------------------------
def insert_scan(con, market, t, rows, kind="full"):
    """Añade un escaneo. rows: [(item_id, min, mv, qty, cheap, cheap_prev)].
    Devuelve False si ese escaneo (mercado y hora) ya estaba."""
    mid = market_id(con, market)
    if con.execute("SELECT 1 FROM scans WHERE market_id=? AND t=?", (mid, int(t))).fetchone():
        return False
    cur = con.execute("INSERT INTO scans (market_id, t, kind, n_items) VALUES (?,?,?,?)",
                      (mid, int(t), kind, len(rows)))
    sid = cur.lastrowid
    con.executemany("INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?)",
                    [(sid, *r) for r in rows])
    return True


def _rows(data):
    for entry in (data or "").split(";"):
        f = entry.split(",") if entry else []
        if len(f) != 6:
            continue
        num = lambda x: float(x) if x else None
        yield (int(f[0]), num(f[1]), num(f[2]), int(f[3]), int(f[4]), int(f[5]))


def _as_list(x):
    if isinstance(x, dict):
        return [x[k] for k in sorted(x)]
    return list(x or [])


def _as_dict(x):
    if isinstance(x, list):
        return {i + 1: v for i, v in enumerate(x)}
    return x or {}


def upsert_items(con, db, seen):
    """Mantiene `items`: datos del catálogo del juego y primera/última vez visto en un escaneo.
    seen: {item_id: (primera_t, última_t)} de los escaneos añadidos ahora."""
    items, vendor = _as_dict(db.get("items")), _as_dict(db.get("vendor"))
    ids = {int(k) for k in items} | {int(k) for k in vendor} | set(seen)
    for i in ids:
        it = items.get(i) or items.get(str(i)) or {}
        first, last = seen.get(i, (None, None))
        c = it.get("c")
        con.execute("""INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT (item_id) DO UPDATE SET
              name = COALESCE(excluded.name, name), quality = COALESCE(excluded.quality, quality),
              stack = COALESCE(excluded.stack, stack), commodity = COALESCE(excluded.commodity, commodity),
              ilvl = COALESCE(excluded.ilvl, ilvl), vendor_sell = COALESCE(excluded.vendor_sell, vendor_sell),
              vendor_buy = COALESCE(excluded.vendor_buy, vendor_buy),
              first_seen = MIN(COALESCE(first_seen, excluded.first_seen), COALESCE(excluded.first_seen, first_seen)),
              last_seen = MAX(COALESCE(last_seen, excluded.last_seen), COALESCE(excluded.last_seen, last_seen))""",
                    (i, it.get("n"), it.get("q"), it.get("st"), None if c is None else int(bool(c)),
                     it.get("il"), it.get("s"), vendor.get(i) or vendor.get(str(i)), first, last))


# ----------------------------------------------------------------------
# Escaneos guardados en otro mercado
# ----------------------------------------------------------------------
# Hasta el 29/11 el addon ponía el mercado según la facción del personaje: un escaneo en Aguasnegras con un
# personaje de la Alianza se guardaba como Alianza (precios de la foto, histórico del día y buffer de escaneos).
# Se detecta comparándolo con la foto de la API de cada casa cuando están cerca en el tiempo: el mismo precio mínimo
# en la mayoría de objetos solo pasa con la misma casa (29/11: 97 % con Aguasnegras, 2 % con la Alianza). Lo
# detectado queda en `misfiled`, porque el escaneo sigue en el juego horas después, cuando la API ya no sirve.
MISFILE_MAX_GAP = 3 * 3600     # foto de la API y escaneo a menos de 3 h
MISFILE_MATCH = 0.6            # parte de objetos con el mismo precio mínimo para decir «es esta casa»
MISFILE_OWN_MAX = 0.2          # y como mucho esta con la casa de su mercado
MISFILE_MIN_ITEMS = 50


def _api_houses(con):
    """{clave de mercado: (casa, t de su última foto)} de las casas de la API, si el archivo las tiene."""
    try:
        rows = con.execute("""SELECT m.key, h.house, (SELECT MAX(t) FROM api_snaps s WHERE s.house = h.house)
                              FROM api_houses h JOIN markets m ON m.market_id = h.market_id""").fetchall()
    except sqlite3.OperationalError:
        return {}
    return {k: (h, t) for k, h, t in rows if t}


def scan_match(con, house, rows, cache=None):
    """Parte de los objetos del escaneo (con precio) con el mismo precio mínimo que la foto actual de la API."""
    cache = {} if cache is None else cache
    if house not in cache:
        cache[house] = dict(con.execute("SELECT item_id, MIN(price) FROM api_live WHERE house=? GROUP BY item_id",
                                        (house,)))
    api = cache[house]
    common = [(i, mn) for i, mn, _mv, qty, *_ in rows if qty and mn is not None and i in api]
    if len(common) < MISFILE_MIN_ITEMS:
        return None
    return sum(1 for i, mn in common if round(mn) == api[i]) / len(common)


def _move(db, src, dst, t):
    """Pasa lo del escaneo `t` del mercado src al dst en OroborosDB: el buffer, los precios con esa hora y el
    histórico con esa hora. Sirve aunque el escaneo ya haya salido del buffer: el resto sigue en el juego."""
    markets = db.get("markets")
    if not isinstance(markets, dict) or src not in markets:
        return
    m = markets[src] or {}
    d = markets.setdefault(dst, {})
    scans = _as_list(m.get("scans"))
    moved = [s for s in scans if isinstance(s, dict) and s.get("t") == t]
    if moved:
        m["scans"] = [s for s in scans if s not in moved]
        d["scans"] = _as_list(d.get("scans")) + moved
    prices = _as_dict(m.get("prices"))
    dprices = _as_dict(d.get("prices"))
    for i in list(prices):
        p = prices[i]
        if isinstance(p, dict) and p.get("t") == t:
            if not (isinstance(dprices.get(i), dict) and (dprices[i].get("t") or 0) > t):
                dprices[i] = p
            del prices[i]
    m["prices"], d["prices"] = prices, dprices
    day = _day(t)
    hist, dhist = _as_dict(m.get("history")), _as_dict(d.get("history"))
    for i, days in hist.items():
        h = days.get(day) if isinstance(days, dict) else None
        if isinstance(h, dict) and h.get("t") == t:
            dhist.setdefault(i, {})[day] = days.pop(day)
    m["history"], d["history"] = hist, dhist


def fix_misfiled(con, db, log=print):
    """Busca en OroborosDB los escaneos guardados en el mercado de otra casa y los pasa al suyo (lo ya
    detectado, de `misfiled`; lo nuevo, comparando con la API). Devuelve [(de, a, t, parecido)]."""
    known = {(mk, t): to for mk, t, to in con.execute("SELECT market, t, moved_to FROM misfiled")}
    houses = _api_houses(con)
    out, cache = [], {}
    for (mk, t), to in known.items():
        _move(db, mk, to, t)
    for mk, m in list(_as_dict(db.get("markets")).items()):
        for s in [s for s in _as_list((m or {}).get("scans")) if isinstance(s, dict) and s.get("t")]:
            t, to, score = s["t"], None, None
            archived = con.execute("""SELECT 1 FROM scans s JOIN markets m USING (market_id)
                                      WHERE m.key=? AND s.t=?""", (mk, t)).fetchone()
            if mk in houses and not archived:       # lo ya archivado se dio por bueno
                rows = list(_rows(s.get("data")))
                near = {k: h for k, (h, ht) in houses.items() if abs(ht - t) <= MISFILE_MAX_GAP}
                if mk in near and len(near) > 1:
                    sc = {k: scan_match(con, h, rows, cache) for k, h in near.items()}
                    best = max((k for k in sc if sc[k] is not None), key=lambda k: sc[k], default=None)
                    if (best and best != mk and sc[best] >= MISFILE_MATCH
                            and (sc.get(mk) or 0) <= MISFILE_OWN_MAX):
                        to, score = best, sc[best]
                        con.execute("INSERT OR REPLACE INTO misfiled VALUES (?,?,?,?)", (mk, t, to, score))
                        con.commit()
            if to:
                _move(db, mk, to, t)
                out.append((mk, to, t, score))
    if out:
        mk, to, t, score = out[-1]
        log(f"{len(out)} escaneo(s) del {_day(t)} guardados en {mk} son de {to} (mismo precio mínimo que su foto "
            f"de la API en el {score:.0%} de los objetos): pasados a su mercado.")
    return out


def append_scans(archive_path, db):
    """Añade los escaneos del buffer de OroborosDB (dict) al archivo.

    Devuelve {"added": filas nuevas, "already": filas que ya estaban, "scans": escaneos nuevos,
    "gap": True si con el buffer lleno ningún escaneo solapa con lo archivado (se perdieron)}.
    """
    con = open_archive(archive_path)
    added = already = new_scans = 0
    gap = False
    seen = {}
    markets = db.get("markets") or {}
    for market, m in (markets.items() if isinstance(markets, dict) else []):
        scans = [s for s in _as_list((m or {}).get("scans")) if isinstance(s, dict) and s.get("t")]
        if not scans:
            continue
        mid = market_id(con, market)
        last = con.execute("SELECT MAX(t) FROM scans WHERE market_id=?", (mid,)).fetchone()[0]
        if last is not None and len(scans) >= 12 and min(s["t"] for s in scans) > last:
            gap = True
        for s in scans:
            rows = list(_rows(s.get("data")))
            if insert_scan(con, market, s["t"], rows):
                added += len(rows)
                new_scans += 1
                for r in rows:
                    f, l = seen.get(r[0], (s["t"], s["t"]))
                    seen[r[0]] = (min(f, s["t"]), max(l, s["t"]))
            else:
                already += len(rows)
    upsert_items(con, db, seen)
    con.commit()
    con.close()
    return {"added": added, "already": already, "scans": new_scans, "gap": gap}


# ----------------------------------------------------------------------
# Histórico diario (para siempre)
# ----------------------------------------------------------------------
def _day(t):
    import datetime
    return datetime.datetime.fromtimestamp(t).date().isoformat()


def update_daily(con, db=None):
    """Recalcula `daily` desde las observaciones (src 'obs') y añade el histórico diario del juego
    (src 'oro') donde no haya observación. Auctionator ('atr') entra con auctionator_source.to_daily."""
    rows = con.execute("""SELECT s.market_id, o.item_id, s.t, o.min, o.mv, o.qty
                          FROM observations o JOIN scans s USING (scan_id)
                          ORDER BY s.market_id, o.item_id, s.t""")
    acc = {}
    for mid, item, t, mn, mv, qty in rows:
        k = (mid, item, _day(t))
        a = acc.get(k)
        if a is None:
            a = acc[k] = {"low": None, "high": None, "mv": None, "qty": 0, "t": t}
        if mn is not None:
            a["low"] = mn if a["low"] is None else min(a["low"], mn)
            a["high"] = mn if a["high"] is None else max(a["high"], mn)
        if mv is not None:
            a["mv"] = mv
        a["qty"] = max(a["qty"], qty or 0)
        a["t"] = t
    # la API (src 'api', tools/oroboros_api.py) gana: un día con API no se pisa con el escaneo del juego
    con.executemany("""INSERT INTO daily VALUES (?,?,?,?,?,?,?,'obs',?)
                       ON CONFLICT (market_id, item_id, day) DO UPDATE SET
                         min_low=excluded.min_low, min_high=excluded.min_high, mv=excluded.mv,
                         qty_max=excluded.qty_max, src='obs', t=excluded.t
                       WHERE daily.src != 'api'""",
                    [(m, i, d, a["low"], a["high"], a["mv"], a["qty"], a["t"]) for (m, i, d), a in acc.items()])
    for market, m in (_as_dict((db or {}).get("markets")).items()):
        mid = market_id(con, market)
        for item, days in _as_dict((m or {}).get("history")).items():
            for day, h in _as_dict(days).items():
                if not isinstance(h, dict):
                    continue
                cur = con.execute("SELECT src FROM daily WHERE market_id=? AND item_id=? AND day=?",
                                  (mid, int(item), day)).fetchone()
                if cur and cur[0] in ("obs", "api"):
                    continue
                con.execute("INSERT OR REPLACE INTO daily VALUES (?,?,?,?,?,?,?,'oro',?)",
                            (mid, int(item), day, h.get("min"), h.get("min"), h.get("mv"), h.get("qty"), h.get("t")))
    con.commit()


# ----------------------------------------------------------------------
# Resumen semanal y retención de los escaneos en bruto
# ----------------------------------------------------------------------
def _week_end_ts(week):
    import datetime
    y, w = week.split("-W")
    last = datetime.date.fromisocalendar(int(y), int(w), 7)
    return int(datetime.datetime.combine(last, datetime.time(23, 59, 59)).timestamp())


def rollup(con, now, keep_days=KEEP_DAYS):
    """Resume en `weekly_band` las semanas ISO completas anteriores a now − keep_days y borra sus
    escaneos en bruto. Antes recalcula `daily` para no perder esos días. Devuelve los escaneos borrados.
    Un intervalo cuenta en la semana de su escaneo inicial; el precio, en la semana del escaneo."""
    import statistics
    from oroboros_hours import contributions, week_of, OBS_SQL
    cutoff = now - keep_days * 86400
    old = con.execute("SELECT scan_id, market_id, t FROM scans WHERE t < ?", (cutoff,)).fetchall()
    weeks = {(mid, week_of(t)) for _, mid, t in old if _week_end_ts(week_of(t)) < cutoff}
    if not weeks:
        return 0
    update_daily(con)
    for mid in {m for m, _ in weeks}:
        key = con.execute("SELECT key FROM markets WHERE market_id=?", (mid,)).fetchone()[0]
        mine = {w for m, w in weeks if m == mid}
        agg = {}
        for c in contributions(con.execute(OBS_SQL, (key,))):
            if c[2] not in mine:
                continue
            a = agg.setdefault((c[1], c[2], c[3]), {"gt": 0.0, "gc": 0.0, "secs": 0.0, "n": 0, "days": set(), "prices": []})
            if c[0] == "price":
                a["prices"].append(c[4])
            else:
                a["gt"] += c[4]; a["gc"] += c[5]; a["secs"] += c[6]; a["n"] += 1; a["days"].add(c[7])
        con.executemany("INSERT OR REPLACE INTO weekly_band VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
            (mid, item, wk, band, a["gt"], a["gc"], a["secs"] / 3600, a["n"], len(a["days"]),
             statistics.median(a["prices"]) if a["prices"] else None, sum(a["prices"]), len(a["prices"]))
            for (item, wk, band), a in agg.items()])
    ids = [sid for sid, mid, t in old if (mid, week_of(t)) in weeks]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        con.execute(f"DELETE FROM observations WHERE scan_id IN ({marks})", chunk)
        con.execute(f"DELETE FROM scans WHERE scan_id IN ({marks})", chunk)
    con.commit()
    return len(ids)


# ----------------------------------------------------------------------
# Del archivo al SQLite del plan
# ----------------------------------------------------------------------
def plan_from_archive(con, plan_path):
    """El histórico del plan sale de `daily`; los precios, de Oroboros.lua (traen profundidad), y los
    objetos sin precio en el juego se completan con su último día del archivo. Devuelve los recuentos."""
    import datetime
    plan = sqlite3.connect(plan_path)
    n_hist = n_price = 0
    have = {(r[0], r[1]) for r in plan.execute("SELECT market, item_id FROM prices")}
    for mid, key in con.execute("SELECT market_id, key FROM markets").fetchall():
        rows = con.execute("""SELECT item_id, day, min_low, mv, qty_max, src, t FROM daily
                              WHERE market_id=? ORDER BY item_id, day""", (mid,)).fetchall()
        plan.execute("DELETE FROM history WHERE market=?", (key,))
        plan.executemany("INSERT INTO history VALUES (?,?,?,?,?,?,?,?)",
                         [(key, i, d, mn, mv, q, "atr" if src == "atr" else "oro", t) for i, d, mn, mv, q, src, t in rows])
        n_hist += len(rows)
        last = {}
        for i, d, mn, mv, q, src, t in rows:
            last[i] = (d, mn, mv, q, src, t)
        for i, (d, mn, mv, q, src, t) in last.items():
            if (key, i) in have or mn is None:
                continue
            if t is None:
                day = datetime.date.fromisoformat(d)
                t = int(datetime.datetime(day.year, day.month, day.day, 12).timestamp())
            plan.execute("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (key, i, mn, mv or mn, q, None, t, None, None, None, None, "atr" if src == "atr" else "oro"))
            plan.execute("INSERT OR IGNORE INTO items (item_id) VALUES (?)", (i,))
            n_price += 1
        # API de Blizzard: el precio de ahora es el más reciente (su última foto, con profundidad real)
        import oroboros_api
        house = oroboros_api.house_for_market(con, key)
        if house is not None:
            t_api, latest = oroboros_api.latest_prices(con, house)
            game_t = {r[0]: r[1] or 0 for r in plan.execute("SELECT item_id, t FROM prices WHERE market=?", (key,))}
            rows_api = [(key, i, mn, mv, q, n, t_api, d1, d2, d3, d4, "api")
                        for i, (mn, mv, q, n, d1, d2, d3, d4) in latest.items() if t_api > game_t.get(i, 0)]
            plan.executemany("INSERT OR REPLACE INTO prices VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows_api)
            plan.executemany("INSERT OR IGNORE INTO items (item_id) VALUES (?)", [(r[1],) for r in rows_api])
            n_price += len(rows_api)
    names = {r[0]: r[1:] for r in con.execute("SELECT item_id, name, quality FROM items WHERE name IS NOT NULL")}
    for i, (name, q) in names.items():
        plan.execute("UPDATE items SET name = COALESCE(name, ?), quality = COALESCE(quality, ?) WHERE item_id=?", (name, q, i))
    plan.commit()
    plan.close()
    return {"history": n_hist, "prices_added": n_price}


# ----------------------------------------------------------------------
# Circuitos (Carrera.lua): las vueltas guardadas en el juego (40 por circuito) se suman al archivo y no se duplican
# ----------------------------------------------------------------------
def append_carrera(con, db, market):
    """Copia OroborosDB.carrera al archivo, en el mercado `market`. Devuelve cuántas vueltas ha leído."""
    import json
    car = _as_dict((db or {}).get("carrera"))
    if not car or not market:
        return 0
    mid, n = market_id(con, market), 0
    for m, d in car.items():
        for l in _as_dict(_as_dict(d).get("laps")).values():
            if not isinstance(l, dict) or not l.get("t"):
                continue
            by = [{"i": int(b.get("i") or 0), "s": int(b.get("s") or 0), "n": int(b.get("n") or 0), "c": int(b.get("c") or 0),
                   "x": b.get("x"), "y": b.get("y")} for b in _as_dict(l.get("by")).values() if isinstance(b, dict)]
            by.sort(key=lambda b: b["s"])
            con.execute("INSERT OR REPLACE INTO carrera_laps (market_id, map, t, secs, stops, n, copper, dry, full, by) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (mid, int(m), int(l["t"]), int(l.get("secs") or 0), int(l.get("N") or 0), int(l.get("n") or 0),
                         int(l.get("c") or 0), int(l.get("dry") or 0), 1 if l.get("full") else 0, json.dumps(by)))
            n += 1
    append_gps(con, car, mid)
    con.commit()
    return n


GPS_TABLE = """CREATE TABLE IF NOT EXISTS carrera_gps (  -- grandes premios (GranPremio.lua): una carrera de N vueltas
    market_id INTEGER, map INTEGER, t INTEGER, secs INTEGER, laps_n INTEGER, n INTEGER, copper INTEGER,
    ab INTEGER,                 -- 1 si se abandonó antes de la última vuelta (no entra en la clasificación)
    zone INTEGER,               -- la zona de carrera con la que se corrió (hora en que se dibujó; 0 = el mapa entero)
    laps TEXT,                  -- JSON [{t, secs, n, c, st, dry, sec: [{n, c, secs}]}]: vuelta a vuelta, con sus sectores
    PRIMARY KEY (market_id, map, t)) WITHOUT ROWID"""


def append_gps(con, car, mid):
    """Copia los grandes premios de OroborosDB.carrera al archivo. Devuelve cuántos ha leído."""
    import json
    con.execute(GPS_TABLE)
    n = 0
    for m, d in car.items():
        for e in _as_dict(_as_dict(d).get("gps")).values():
            if not isinstance(e, dict) or not e.get("t"):
                continue
            laps = []
            for l in _as_dict(e.get("laps")).values():
                if not isinstance(l, dict):
                    continue
                sec = [{"n": int(x.get("n") or 0), "c": int(x.get("c") or 0), "secs": int(x.get("secs") or 0)}
                       for x in _as_dict(l.get("sec")).values() if isinstance(x, dict)]
                laps.append({"t": int(l.get("t") or 0), "secs": int(l.get("secs") or 0), "n": int(l.get("n") or 0),
                             "c": int(l.get("c") or 0), "st": int(l.get("st") or 0), "dry": int(l.get("dry") or 0), "sec": sec})
            con.execute("INSERT OR REPLACE INTO carrera_gps (market_id, map, t, secs, laps_n, n, copper, ab, zone, laps) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (mid, int(m), int(e["t"]), int(e.get("secs") or 0), int(e.get("N") or 0), int(e.get("n") or 0),
                         int(e.get("c") or 0), 1 if e.get("ab") else 0, int(e.get("z") or 0), json.dumps(laps)))
            n += 1
    return n


# ----------------------------------------------------------------------
# Farmeo medido (docs/farmeo.md, sección 5): visitas (cada una se sustituye por su versión más reciente) y los totales
# del método anterior
# ----------------------------------------------------------------------
def append_farm(con, db, market):
    """Copia OroborosDB.farm al archivo, en el mercado `market`. Devuelve (criaturas, subzonas de recolección)."""
    import json
    farm = (db or {}).get("farm") or {}
    if not (farm or (db or {}).get("farmPlaces") or (db or {}).get("farmMaps")) or not market:
        return 0, 0
    mid = market_id(con, market)
    items = lambda t: json.dumps({str(k): v for k, v in _as_dict(t).items()})
    n_m = n_g = 0
    for m in _as_dict(farm.get("mobs")).values():
        if not isinstance(m, dict) or not m.get("npc"):
            continue
        con.execute("INSERT OR REPLACE INTO farm_mobs (market_id, npc, sub, zone, map, kills, copper, secs, items, span) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (mid, int(m["npc"]), m.get("sub") or "", m.get("zone"), m.get("map"), m.get("kills") or 0,
                     m.get("copper") or 0, m.get("secs") or 0, items(m.get("items")), m.get("span") or 0))
        n_m += 1
    for g in _as_dict(farm.get("gather")).values():
        if not isinstance(g, dict):
            continue
        con.execute("INSERT OR REPLACE INTO farm_gather (market_id, sub, zone, map, nodes, items, secs, span) "
                    "VALUES (?,?,?,?,?,?,?,?)", (mid, g.get("sub") or "", g.get("zone"), g.get("map"), g.get("nodes") or 0,
                                                 items(g.get("items")), g.get("secs") or 0, g.get("span") or 0))
        n_g += 1
    for v in _as_dict(farm.get("visits")).values():
        if not isinstance(v, dict) or not v.get("t0") or not v.get("zone") or \
                not ((v.get("kills") or 0) + (v.get("nodes") or 0) or v.get("inst")):     # una mazmorra no tiene muertes ni nodos
            continue
        subs = {}
        for name, b in _as_dict(v.get("subs")).items():
            subs[str(name)] = {"secs": b.get("secs") or 0, "kills": b.get("kills") or 0, "nodes": b.get("nodes") or 0,
                               "copper": b.get("copper") or 0, "items": _as_dict(b.get("items")),
                               "mobs": {str(n): {"kills": m.get("kills") or 0, "copper": m.get("copper") or 0,
                                                 "items": _as_dict(m.get("items"))} for n, m in _as_dict(b.get("mobs")).items()}}
        con.execute("INSERT OR REPLACE INTO farm_visits (market_id, char, t0, zone, t1, map, secs, kills, nodes, subs) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (market_id(con, v.get("mk") or market), v.get("c") or "?", int(v["t0"]), v["zone"], int(v.get("t1") or v["t0"]),
                     v.get("map"), v.get("secs") or 0, v.get("kills") or 0, v.get("nodes") or 0, json.dumps(subs, ensure_ascii=False)))
    for p in _as_dict(farm.get("picks")).values():      # apuntes para la ruta: el mismo apunte no se duplica
        if not isinstance(p, dict) or not p.get("t") or not p.get("m") or p.get("x") is None or p.get("y") is None:
            continue
        con.execute("INSERT OR REPLACE INTO farm_picks (market_id, char, t, map, x, y, kind, id, copper, items) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (mid, p.get("c") or "?", int(p["t"]), int(p["m"]), round(float(p["x"]), 4), round(float(p["y"]), 4),
                     p.get("k") or "n", int(p.get("id") or 0), p.get("cu") or 0, items(p.get("it"))))
    for p in _as_dict(farm.get("obs")).values():        # lo observado en cada punto: tampoco se duplica
        if not isinstance(p, dict) or not p.get("t") or not p.get("m") or p.get("x") is None or p.get("y") is None or not p.get("s"):
            continue
        con.execute("INSERT OR REPLACE INTO farm_obs (market_id, char, t, map, x, y, s, w, id, o) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (mid, p.get("c") or "?", int(p["t"]), int(p["m"]), round(float(p["x"]), 4), round(float(p["y"]), 4),
                     str(p["s"]), str(p.get("w") or ""), int(p.get("id") or 0), 1 if p.get("o") else 0))
    for p in _as_dict(farm.get("paths")).values():      # tramos medidos con PathLab: el último de cada pareja manda
        if not isinstance(p, dict) or not p.get("m") or any(p.get(k) is None for k in ("ax", "ay", "bx", "by", "yd")):
            continue
        flat = [float(v) for _, v in sorted(_as_dict(p.get("p")).items(), key=lambda kv: int(kv[0]))]
        con.execute("INSERT OR REPLACE INTO farm_paths (market_id, map, ax, ay, bx, by, yards, pts, t) VALUES (?,?,?,?,?,?,?,?,?)",
                    (mid, int(p["m"]), round(float(p["ax"]), 4), round(float(p["ay"]), 4), round(float(p["bx"]), 4),
                     round(float(p["by"]), 4), int(p["yd"]), json.dumps([[flat[k], flat[k + 1]] for k in range(0, len(flat) - 1, 2)]),
                     int(p.get("t") or 0)))
    sizes = {str(k): v for k, v in _as_dict(farm.get("mapSize")).items() if isinstance(v, dict)}
    if sizes:                                           # tamaño de cada mapa en yardas: se suman los nuevos
        row = con.execute("SELECT value FROM meta WHERE key = 'farm_mapsize'").fetchone()
        con.execute("INSERT OR REPLACE INTO meta VALUES ('farm_mapsize', ?)", (json.dumps(dict(json.loads(row[0]) if row else {}, **sizes)),))
    for npc, n in _as_dict(farm.get("npcs")).items():
        if isinstance(n, dict):
            con.execute("INSERT OR REPLACE INTO farm_npcs VALUES (?,?,?,?)", (int(npc), n.get("name"), n.get("lvl"), n.get("cls")))
    # desde cuándo el juego cuenta bien lo recogido (Farm.lua, 26/12): lo anterior se corrige al leerlo. Vale la primera fecha.
    qfix = _as_dict(farm.get("qfix"))
    if qfix.get("t"):
        row = con.execute("SELECT value FROM meta WHERE key = 'farm_qfix'").fetchone()
        old = json.loads(row[0]) if row else {}
        con.execute("INSERT OR REPLACE INTO meta VALUES ('farm_qfix', ?)", (json.dumps({
            "t": min(int(qfix["t"]), old.get("t") or int(qfix["t"])), "slot": qfix.get("slot") or 0, "bag": qfix.get("bag") or 0}),))
    # nombres que el juego resolvió para los sitios de Farmeo.lua (FarmPanel.lua): para la página
    for key, field in (("farm_places", "farmPlaces"), ("farm_maps", "farmMaps")):
        val = _as_dict((db or {}).get(field))
        if val:
            con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps({str(k): v for k, v in val.items()},
                                                                                     ensure_ascii=False)))
    con.commit()
    return n_m, n_g
