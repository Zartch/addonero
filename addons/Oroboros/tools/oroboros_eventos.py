"""
Oroboros — eventos que mueven precios (docs/planes/2026-12-17-eventos.md).

Tres cosas, y solo la primera puede acabar en una compra:
  calendario   – fechas y objetos de catalog.json, con lo que subió cada objeto la última vez
  noticias     – tools/oroboros_noticias.py (las lee el panel)
  movimientos  – objetos que suben mucho en las dos facciones a la vez: algo pasa, hay que mirar qué

«Lo que subió la última vez» se mide en el archivo (tabla daily, lo más barato de cada día) y se le quita
lo que subió el mercado entero en esos mismos días.
"""
import datetime
import statistics
from collections import defaultdict

BASE = (-21, -8)       # días respecto al comienzo: el precio de antes, cuando aún no se notaba
OPEN = (-1, 3)         # y el de la apertura, que es cuando se vende
MIN_BASE, MIN_OPEN = 4, 3
MIN_RISE = 1.15        # por debajo de esto, «la última vez no subió»
CAUTION = 0.5          # con una o dos veces medidas, se cuenta solo con la mitad de aquella subida
CTRL_MIN = 50          # objetos que hacen falta para saber cuánto subió el mercado entero
AHEAD = 120            # días que enseña el calendario
MOVE = 1.6             # movimientos: los 3 últimos días frente a la semana anterior, en las dos casas
MOVE_PRICE, MOVE_QTY, MOVE_TOP = 50, 100, 10
# Probado con el archivo del 23/11 al 17/12/2026, comprando el día del aviso y vendiendo 5 días después
MOVE_TEST = {"n": 69, "won": 23, "lost": 30}


def _shift(day, n):
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=n)).isoformat()


def _days(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def dates(ev):
    """[(comienzo, fin o None)] de un evento del catálogo, en orden. Sin fecha, lista vacía."""
    if ev.get("dates"):
        return sorted((d[0], d[1] if len(d) > 1 else None) for d in ev["dates"])
    return [(ev["date"], None)] if ev.get("date") else []


def _lows(con, mid, d0, d1):
    out = defaultdict(dict)
    for i, day, p in con.execute("SELECT item_id, day, min_low FROM daily WHERE market_id=? AND day BETWEEN ? AND ? "
                                 "AND min_low > 0", (mid, d0, d1)):
        out[i][day] = p
    return out


def _med(days, a, b, least):
    v = [p for d, p in days.items() if a <= d <= b]
    return statistics.median(v) if len(v) >= least else None


def measure(con, mid, start, items, today):
    """Lo que subió cada objeto al empezar un evento. None si aún no hay días bastantes.
    → {"start", "ctrl": subida del mercado entero, "items": {objeto: {"base", "open", "rise"}}}"""
    b0, b1, o0, o1 = (_shift(start, n) for n in BASE + OPEN)
    o1 = min(o1, _shift(today, -1))                    # el día de hoy está a medias
    moves = {}
    for i, days in _lows(con, mid, b0, o1).items():
        base, opened = _med(days, b0, b1, MIN_BASE), _med(days, o0, o1, MIN_OPEN)
        if base and opened:
            moves[i] = (base, opened)
    if len(moves) < CTRL_MIN:
        return None
    ctrl = statistics.median(o / b for b, o in moves.values())
    return {"start": start, "ctrl": ctrl,
            "items": {i: {"base": moves[i][0], "open": moves[i][1], "rise": moves[i][1] / moves[i][0] / ctrl}
                      for i in items if i in moves}}


def _mid(con, market):
    r = con.execute("SELECT market_id FROM markets WHERE key=?", (market,)).fetchone()
    return r[0] if r else None


def learn(con, market, catalog, today):
    """{evento: [mediciones de las veces que ya ha pasado, de la más vieja a la última]}"""
    mid, out = _mid(con, market), {}
    if mid is None:
        return out
    for ev in catalog.get("events", []):
        for start, _ in dates(ev):
            m = measure(con, mid, start, ev.get("items", []), today) if start < today else None
            if m:
                out.setdefault(ev["name"], []).append(m)
    return out


def rise(memory, name, item):
    """(subida mediana de ese objeto en las veces medidas, cuántas veces), o (None, 0)."""
    v = [m["items"][item]["rise"] for m in (memory or {}).get(name, []) if item in m["items"]]
    return (statistics.median(v), len(v)) if v else (None, 0)


def seen(memory, name, item):
    """(precio de antes, precio al empezar), medianas de las veces medidas; None si no hay ninguna."""
    v = [m["items"][item] for m in (memory or {}).get(name, []) if item in m["items"]]
    return tuple(statistics.median(x[k] for x in v) for k in ("base", "open")) if v else None


def uplift(memory, ev, item):
    """(multiplicador con el que contar, veces medidas), o None si no hay motivo para comprar.
    Lo medido manda sobre lo supuesto (`uplift` del catálogo); sin ninguna de las dos cosas, nada."""
    r, n = rise(memory, ev["name"], item)
    if n:
        return (1 + (r - 1) * CAUTION, n) if r >= MIN_RISE else None
    return (ev["uplift"], 0) if ev.get("uplift") else None


def calendar(data, ideas=()):
    """Lo que viene (y lo que está en marcha) y lo que ya pasó, para la página."""
    memory, evs = getattr(data, "event_memory", None) or {}, data.catalog.get("events", [])
    by_name = {e["name"]: e for e in evs}
    inc = {c["item"] for c in ideas if c.get("included") and c.get("event")}
    price = lambda i: (data.stats(i) or {}).get("mv")
    nxt, past = [], []
    for ev in evs:
        ds = dates(ev)
        cur = next(((s, e) for s, e in ds if (e or s) >= data.today), None)
        if cur and _days(data.today, cur[0]) > AHEAD:
            cur = None
        if cur or not ds:
            rows = []
            # un evento sin objetos propios puede parecerse a otros que ya pasaron
            for src in [ev] + [by_name[n] for n in ev.get("like", []) if n in by_name]:
                for i in src.get("items", []):
                    r, n = rise(memory, src["name"], i)
                    rows.append({"id": i, "name": data.name(i), "now": price(i), "rise": r, "times": n,
                                 "in_plan": i in inc})
            rows.sort(key=lambda x: (x["rise"] is None, -(x["rise"] or 0), x["name"]))
            nxt.append({"name": ev["name"], "start": cur[0] if cur else None, "end": cur[1] if cur else None,
                        "days": _days(data.today, cur[0]) if cur else None, "when": ev.get("when"),
                        "note": ev.get("note"), "source": ev.get("source"), "verified": bool(ev.get("verified")),
                        "like": ev.get("like", []), "items": rows})
        for m in memory.get(ev["name"], []):
            rows = [{"id": i, "name": data.name(i), "now": price(i), **v} for i, v in m["items"].items()]
            rows.sort(key=lambda x: -x["rise"])
            past.append({"name": ev["name"], "start": m["start"], "ctrl": m["ctrl"], "items": rows,
                         "up": sum(1 for x in rows if x["rise"] >= MIN_RISE)})
    nxt.sort(key=lambda e: (e["start"] is None, e["start"] or ""))
    past.sort(key=lambda e: e["start"], reverse=True)
    return {"next": nxt, "past": past, "min_rise": MIN_RISE}


def _other(market):
    for a, b in (("-Alliance", "-Horde"), ("-Horde", "-Alliance")):
        if market and market.endswith(a):
            return market[:-len(a)] + b
    return None


def _move(days, qty, last):
    """(antes, ahora, en venta) si el objeto sube de verdad, o None."""
    if last not in days:
        return None
    base = _med(days, _shift(last, -9), _shift(last, -3), MIN_BASE)
    mid, now = _med(days, _shift(last, -5), _shift(last, -3), 2), _med(days, _shift(last, -2), last, 2)
    if not (base and mid and now) or base < MOVE_PRICE:
        return None
    q = statistics.median(qty.values())
    # sube frente a la semana anterior, sigue subiendo y hoy no ha vuelto a caer
    if q < MOVE_QTY or now < base * MOVE or now < mid * 1.1 or days[last] < now * 0.95:
        return None
    return base, now, q


def moves(con, market, today, name=str, skip=(), catalog=None):
    """Objetos que suben mucho en la Alianza y en la Horda a la vez. No es una señal de compra (MOVE_TEST)."""
    other = _other(market)
    mids = [_mid(con, market), _mid(con, other) if other else None]
    out = {"rows": [], "day": None, "test": MOVE_TEST, "move": MOVE}
    if None in mids:
        return out
    found = []
    for mid in mids:
        day = con.execute("SELECT MAX(day) FROM daily WHERE market_id=? AND day<=?", (mid, today)).fetchone()[0]
        if not day or _days(day, today) > 2:           # sin fotos recientes no hay nada que decir
            return out
        out["day"] = out["day"] or day
        price, qty = defaultdict(dict), defaultdict(dict)
        for i, d, p, q in con.execute("SELECT item_id, day, min_low, qty_max FROM daily WHERE market_id=? "
                                      "AND day BETWEEN ? AND ? AND min_low > 0", (mid, _shift(day, -9), day)):
            price[i][d], qty[i][d] = p, q or 0
        got = {}
        for i in price:
            m = _move(price[i], qty[i], day) if i not in skip else None
            if m:
                got[i] = m
        found.append(got)
    evs = defaultdict(list)
    for ev in (catalog or {}).get("events", []):
        for i in ev.get("items", []):
            evs[i].append(ev["name"])
    for i in found[0].keys() & found[1].keys():
        (b, n, q), (ob, on, _) = found[0][i], found[1][i]
        out["rows"].append({"id": i, "name": name(i), "base": b, "now": n, "qty": round(q), "up": n / b, "other_up": on / ob,
                            "events": evs.get(i, [])})
    out["rows"].sort(key=lambda r: (-(r["now"] - r["base"]) * r["qty"], r["id"]))      # donde más oro se mueve
    out["rows"] = out["rows"][:MOVE_TOP]
    return out
