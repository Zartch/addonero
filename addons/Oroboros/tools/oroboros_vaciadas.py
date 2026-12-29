#!/usr/bin/env python3
"""
Oroboros: vaciadas (docs/vaciadas.md). Una vaciada es cuando se llevan lo barato de un objeto y el mínimo
salta (29/12: la gromsanguina pasó de 34 s a 44–50 s en una hora, un domingo y un lunes de raid, y en tres
horas había vuelto).

Dos cosas:
  - detectar: recorre el detalle por hora de la API (api_item_hour, que se borra a los 14 días) y apunta cada
    vaciada en `api_drain`, una fila por vaciada y para siempre: de qué precio salió, hasta dónde llegó, cuánto
    había y cuánto se llevaron. Se repasa en cada descarga (solo los 3 últimos días).
  - resumir: por objeto, cuántas hubo, cuánto suben, qué días y a qué hora, y a qué precio poner una orden de
    24 h (el que más deja de media con lo que ha pasado estos días). Va a Resumen.lua (bloque `vaciadas`).

Los números son lo que ya pasó, no una predicción: la orden puede no entrar, y entonces se pierde el depósito.

Uso:
  python oroboros_vaciadas.py work/archivo.sqlite            # repasa todo el detalle y enseña el resumen
  python oroboros_vaciadas.py work/archivo.sqlite --item 8846
"""
import argparse
import datetime
import sqlite3
import statistics
import sys
import time
from collections import defaultdict

RISE = 1.20          # el mínimo salta al menos un 20 % sobre su base
BASE_N = 12          # base: mediana del mínimo de las 12 fotos tranquilas anteriores…
BASE_MIN = 4         # …con al menos 4
BASE_SPAN = 18 * 3600   # y no más viejas que esto
END = 1.08           # acaba cuando el mínimo vuelve a menos de un 8 % sobre la base…
MAX_H = 24           # …o a las 24 h (entonces no era una vaciada: es el precio nuevo)
LOOK = 3 * 3600      # lo que había y lo que se llevaron se mira desde 3 h antes del salto
MIN_STOCK = 100      # con menos unidades a la venta, un salto es un cebo comprado, no una vaciada
MIN_GONE = 0.10      # se llevaron al menos el 10 % de lo que había
MIN_VALUE = 10000    # …y lo que se llevaron valía al menos 1 oro a precio de base (lo demás es ruido)
RECENT = 3 * 86400   # en cada descarga se repasan los 3 últimos días

EVENT_DAYS = 60      # el resumen cuenta las vaciadas de los últimos 60 días
MIN_EVENTS = 2       # con menos de 2 no se dice nada
ORDER_DAYS = 21      # la orden se elige con los 21 últimos días de `daily`…
ORDER_MIN_DAYS = 7   # …si hay al menos 7
ORDER_MIN_UP = 1.05  # una orden a menos de un 5 % sobre la base no merece el depósito
ORDER_MAX_UP = 3.0   # ni se propone más del triple: eso es un dato suelto
ORDER_MIN_FILL = 3   # la orden tiene que haber entrado al menos 3 días
AH_CUT = 0.05        # comisión de la subasta (como `ahCut` del addon)
WD_SHARE = 0.25      # un día de la semana se nombra si tiene al menos la cuarta parte de las vaciadas

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_drain (          -- vaciadas: una fila por vaciada, para siempre
    house INTEGER, item_id INTEGER,
    t0 INTEGER,                 -- primera foto con el mínimo ya arriba
    base REAL,                  -- mínimo habitual de antes (mediana de las fotos tranquilas)
    q0 INTEGER,                 -- lo más que hubo a la venta en las 3 h de antes
    peak REAL, t_peak INTEGER,  -- hasta dónde llegó el mínimo, y cuándo
    gone INTEGER,               -- unidades que se llevaron hasta el pico (vendidas, compras parciales y reventa)
    t_end INTEGER,              -- cuándo volvió a su base; vacío si sigue arriba
    PRIMARY KEY (house, item_id, t0)) WITHOUT ROWID;
"""


def ensure(con):
    con.executescript(SCHEMA)


# ----------------------------------------------------------------------
# Detección
# ----------------------------------------------------------------------
def find(series):
    """series: [(t, mínimo o None, unidades o None, movidas)] de un objeto, por orden de hora.
    Devuelve las vaciadas: [{"t0", "base", "q0", "peak", "t_peak", "gone", "t_end"}]."""
    out, calm, ev, acc = [], [], None, 0
    for i, (t, mn, qty, moved) in enumerate(series):
        moved = moved or 0
        if ev:
            acc += moved
            if mn is None:
                continue                      # agotado: sigue arriba
            if mn > ev["peak"]:
                ev["peak"], ev["t_peak"] = mn, t
                ev["gone"] += acc
                acc = 0
            if mn <= ev["base"] * END or t - ev["t0"] > MAX_H * 3600:
                ev["t_end"] = t
                # si no volvió, el precio de la vaciada es la base nueva
                calm = [(t, mn)] if mn > ev["base"] * END else calm + [(t, mn)]
                out.append(ev)
                ev = None
            continue
        if mn is None:
            continue
        calm = [c for c in calm if t - c[0] <= BASE_SPAN][-BASE_N:]
        if len(calm) >= BASE_MIN:
            base = statistics.median(c[1] for c in calm)
            if base > 0 and mn >= base * RISE:
                before = [s for s in series[max(0, i - 8):i + 1] if t - s[0] <= LOOK]
                q0 = max((s[2] or 0) for s in before)
                gone = sum((s[3] or 0) for s in before)
                if q0 >= MIN_STOCK and gone >= q0 * MIN_GONE and gone * base >= MIN_VALUE:
                    ev = {"t0": t, "base": base, "q0": q0, "peak": mn, "t_peak": t, "gone": gone, "t_end": None}
                    acc = 0
                    continue
        calm.append((t, mn))
    if ev:
        out.append(ev)
    return out


def detect(con, house=None, since=None):
    """Repasa el detalle por hora y deja en api_drain las vaciadas que empiezan desde `since` (todas si es None).
    Las de antes no se tocan. Devuelve cuántas ha apuntado."""
    ensure(con)
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='api_item_hour'").fetchone():
        return 0
    has_resold = con.execute("SELECT 1 FROM sqlite_master WHERE name='api_item_resold'").fetchone()
    houses = [house] if house is not None else [r[0] for r in con.execute("SELECT DISTINCT house FROM api_snaps")]
    n = 0
    for h in houses:
        lo = 0 if since is None else since - BASE_SPAN - MAX_H * 3600
        series = defaultdict(list)
        q = ("""SELECT h.item_id, h.t, h.min, h.qty, COALESCE(h.sold, 0) + COALESCE(h.partial, 0) + COALESCE(r.resold, 0)
                FROM api_item_hour h LEFT JOIN api_item_resold r ON r.house = h.house AND r.t = h.t AND r.item_id = h.item_id
                WHERE h.house = ? AND h.t >= ? ORDER BY h.item_id, h.t""" if has_resold else
             """SELECT item_id, t, min, qty, COALESCE(sold, 0) + COALESCE(partial, 0) FROM api_item_hour
                WHERE house = ? AND t >= ? ORDER BY item_id, t""")
        for item, t, mn, qty, moved in con.execute(q, (h, lo)):
            series[item].append((t, mn, qty, moved))
        rows = []
        for item, s in series.items():
            if max((x[2] or 0) for x in s) < MIN_STOCK:
                continue
            for e in find(s):
                if since is None or e["t0"] >= since:
                    rows.append((h, item, e["t0"], e["base"], e["q0"], e["peak"], e["t_peak"], e["gone"], e["t_end"]))
        with con:
            con.execute("DELETE FROM api_drain WHERE house = ? AND t0 >= ?", (h, since or 0))
            con.executemany("INSERT OR REPLACE INTO api_drain VALUES (?,?,?,?,?,?,?,?,?)", rows)
        n += len(rows)
    return n


# ----------------------------------------------------------------------
# Resumen por objeto
# ----------------------------------------------------------------------
def order_price(days):
    """days: [(día, mv, min_high)] por orden. Devuelve (base, orden, entra, días) o None.
    base = mediana del valor de mercado de los 3 últimos días. Cada día se mira cuánto subió su mínimo más
    alto sobre la base de los 3 días de antes (lo que sabías al publicar la víspera). La orden es la subida
    que más deja de media: (veces que habría entrado) × (lo que sube)."""
    days = [d for d in days if d[1]]
    if len(days) < 2:
        return None
    ups = []
    for i in range(1, len(days)):
        prev = [d[1] for d in days[max(0, i - 3):i]]
        if prev and days[i][2]:
            ups.append(days[i][2] / statistics.median(prev))
    ups = ups[-ORDER_DAYS:]
    if len(ups) < ORDER_MIN_DAYS:
        return None
    best = None
    for r in sorted(set(ups)):
        if r < ORDER_MIN_UP:
            continue
        k = sum(1 for u in ups if u >= r)
        if r > ORDER_MAX_UP or k < ORDER_MIN_FILL:
            continue
        score = k / len(ups) * (r - 1)
        if best is None or score > best[0]:
            best = (score, r, k)
    if not best:
        return None
    base = statistics.median(d[1] for d in days[-3:])
    return base, base * best[1], best[2], len(ups)


def chance(fill, days):
    """Con qué probabilidad cuento que entra la orden: una entrada menos de las vistas, porque la orden se eligió
    mirando esos mismos días y eso siempre sale mejor de lo que luego pasa."""
    return max(0, fill - 1) / days if days else 0.0


def _mode_share(values, share):
    """Los valores con al menos `share` de las apariciones, del más al menos frecuente."""
    cnt = defaultdict(int)
    for v in values:
        cnt[v] += 1
    return [v for v, c in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])) if c >= len(values) * share]


def summary(con, market_id, house, now=None, items=None, create=True):
    """{objeto: {"base", "order", "fill", "days", "n", "up", "gone", "q0", "wd", "band", "last", "buy"}} de los
    objetos con vaciadas. up = subida mediana (peak/base); wd = días de la semana (0 = lunes) en los que suelen
    caer; band = franja de 4 h del pico; buy = precio de compra por debajo del cual revender sale a cuenta
    (comisión descontada, y vendiendo a la base lo que no entre)."""
    if create:
        ensure(con)
    now = now or time.time()
    evs = defaultdict(list)
    for item, base, q0, peak, t_peak, gone in con.execute(
            "SELECT item_id, base, q0, peak, t_peak, gone FROM api_drain WHERE house = ? AND t0 >= ? ORDER BY t0",
            (house, now - EVENT_DAYS * 86400)):
        if items is None or item in items:
            evs[item].append((base, q0, peak, t_peak, gone))
    out = {}
    since = (datetime.date.fromtimestamp(now) - datetime.timedelta(days=ORDER_DAYS + 4)).isoformat()
    for item, es in evs.items():
        if len(es) < MIN_EVENTS:
            continue
        days = con.execute("SELECT day, mv, min_high FROM daily WHERE market_id = ? AND item_id = ? AND day >= ? ORDER BY day",
                           (market_id, item, since)).fetchall()
        o = order_price(days)
        if not o:
            continue
        base, order, fill, nd = o
        f = chance(fill, nd)
        when = [datetime.datetime.fromtimestamp(e[3]) for e in es]
        out[item] = {
            "base": base, "order": order, "fill": fill, "days": nd, "n": len(es),
            "up": statistics.median(e[2] / e[0] for e in es),
            "gone": statistics.median(e[4] for e in es), "q0": statistics.median(e[1] for e in es),
            "wd": _mode_share([w.weekday() for w in when], WD_SHARE),
            "band": _mode_share([w.hour // 4 for w in when], 0)[0],
            "last": max(when).strftime("%Y%m%d"),
            "buy": (1 - AH_CUT) * (f * order + (1 - f) * base),
        }
    return out


def for_market(archive_or_con, market_key, now=None):
    """summary() del mercado del juego `market_key` (solo lee). {} si el archivo no tiene casa de la API o tablas."""
    con = sqlite3.connect(archive_or_con, timeout=30) if isinstance(archive_or_con, str) else archive_or_con
    try:
        r = con.execute("""SELECT h.house, h.market_id FROM api_houses h JOIN markets m USING (market_id)
                           WHERE m.key = ? ORDER BY h.house LIMIT 1""", (market_key,)).fetchone()
        if not r or not con.execute("SELECT 1 FROM sqlite_master WHERE name='api_drain'").fetchone():
            return {}
        return summary(con, r[1], r[0], now, create=False)
    except sqlite3.OperationalError:
        return {}
    finally:
        if isinstance(archive_or_con, str):
            con.close()


SHARE = 0.25         # de lo que se llevan en una vaciada, cuento con que tuyo sea como mucho la cuarta parte


CHEAP = 0.90         # barato para guardar: valor de mercado un 10 % o más por debajo del precio que compensa…
MIN_BET = 10000      # …y que la apuesta deje al menos 1 oro de media con las unidades que caben


def cheap(d, mv):
    """¿Está barato para comprar y vender en la vaciada? Con el valor de mercado, como la base (el mínimo siempre
    va algo por debajo). `buy` ya es lo que se espera cobrar, comisión descontada."""
    return bool(mv and mv <= d["buy"] * CHEAP and (d["buy"] - mv) * d["gone"] * SHARE >= MIN_BET)


def extra(qty, drains, prices):
    """Lo que dejaría de más vender en la vaciada lo sacado. qty: {objeto: unidades}; prices: {objeto: precio al que
    ya está valorado}. Solo cuenta hasta SHARE de lo que se llevan en una vaciada, y la subida pesada por las veces
    que cuento con que entre (chance). Devuelve (cobre de más, [(objeto, unidades que caben, orden, entra, días)])."""
    total, rows = 0.0, []
    for it, q in qty.items():
        d = drains.get(it)
        p = prices.get(it)
        if not d or not p or d["order"] <= p:
            continue
        n = min(q, d["gone"] * SHARE)
        total += n * (d["order"] - p) * chance(d["fill"], d["days"])
        rows.append((it, n, d["order"], d["fill"], d["days"]))
    rows.sort(key=lambda r: -(r[1] * r[2]))
    return total, rows


def to_string(d):
    """base;orden;entra;días;vaciadas;subida %;se llevan;había;días de la semana;franja;último día;compra"""
    r = lambda x: str(int(x + 0.5))
    return ";".join([r(d["base"]), r(d["order"]), str(d["fill"]), str(d["days"]), str(d["n"]),
                     r((d["up"] - 1) * 100), r(d["gone"]), r(d["q0"]), "".join(str(w) for w in d["wd"]),
                     str(d["band"]), d["last"], r(d["buy"])])


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive")
    ap.add_argument("--item", type=int)
    ap.add_argument("--house", type=int, default=111)
    a = ap.parse_args()
    con = sqlite3.connect(a.archive, timeout=30)
    n = detect(con)
    print(f"{n} vaciadas en el detalle por hora.")
    mid = con.execute("SELECT market_id FROM api_houses WHERE house = ?", (a.house,)).fetchone()[0]
    names = dict(con.execute("SELECT item_id, name FROM items"))
    s = summary(con, mid, a.house, items={a.item} if a.item else None)
    wd = "LMXJVSD"
    for item, d in sorted(s.items(), key=lambda kv: -kv[1]["gone"] * (kv[1]["order"] - kv[1]["base"])):
        print(f"{(names.get(item) or str(item))[:30]:30} base {d['base'] / 100:7.2f}  orden {d['order'] / 100:7.2f} "
              f"(entra {d['fill']}/{d['days']})  {d['n']} vaciadas, +{(d['up'] - 1) * 100:.0f} %, se llevan {d['gone']:.0f} "
              f"de {d['q0']:.0f}  {''.join(wd[w] for w in d['wd'])} {d['band'] * 4}-{d['band'] * 4 + 4} h  compra < {d['buy'] / 100:.2f}")
    if a.item:
        f = lambda t: datetime.datetime.fromtimestamp(t).strftime("%a %d/%m %H:%M") if t else "sigue"
        for r in con.execute("SELECT t0, base, q0, peak, t_peak, gone, t_end FROM api_drain WHERE house=? AND item_id=? ORDER BY t0",
                             (a.house, a.item)):
            print(f"  {f(r[0])}: de {r[1] / 100:.2f} a {r[3] / 100:.2f} ({f(r[4])}), había {r[2]}, se llevaron {r[5]}, vuelve {f(r[6])}")
    con.close()


if __name__ == "__main__":
    main()
