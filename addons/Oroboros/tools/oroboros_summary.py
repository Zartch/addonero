#!/usr/bin/env python3
"""
Oroboros: resumen de precios por objeto al estilo CamelCamelCamel (fase 2, docs/hoja-de-ruta.md).

Calcula desde el archivo (`daily` y las franjas) unas pocas cifras por objeto y las escribe en
`Oroboros/Resumen.lua`, que el addon carga al entrar o con /reload (solo lectura: no engorda Oroboros.lua).

Cadena por objeto, campos separados por «;» (vacío = sin dato), cobre entero, días AAAAMMDD:
  hoy;med7;med30;med90;min;diaMin;max;diaMax;franjaVenta;franjaBarata;semanas;dias;ultimoDia;vendidasDia;fuente
  vendidasDia = vendidas por día; fuente = de dónde sale (ver sold_estimate): «alta» o «media» (demanda de la
  API con esa confianza), «bajadas» (lo que baja cada día lo publicado, como el plan) o «baja» (demanda de la
  API con pocos días o poco estable). El addon marca «sin confianza» lo que no es «alta» ni «media».
  Bloque aparte `vaciadas`, por mercado y objeto (oroboros_vaciadas.to_string):
  base;orden;entra;días;vaciadas;subida %;se llevan;había;días de la semana (0 = lunes);franja;último día;compra
  semanas = 13 medias semanales (ISO) y dias = 14 valores diarios, del más antiguo al más reciente,
  separados por comas. El precio seguido es el valor de mercado diario (daily.mv).

Uso:
  python oroboros_summary.py work/archivo.sqlite [--out Oroboros/Resumen.lua]
"""
import argparse
import datetime
import os
import sqlite3
import sys
import time

import oroboros_cebos

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "..", "Oroboros", "Resumen.lua")
ACTIVE_DAYS = 90
HOUR_MIN_DIFF = 0.10       # mismas condiciones que el plan para mencionar una franja


def _r(x):
    return "" if x is None else str(int(x + 0.5))


def _mean(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def _ymd(day):
    return day.replace("-", "")


def _sold_txt(x):
    if x is None:
        return ""
    return f"{x:.1f}".rstrip("0").rstrip(".") if x < 10 else str(int(x + 0.5))


def sold_estimate(dm_item, qty_hist):
    """Vendidas al día y su fuente, o (None, None).
    dm_item: lo de demand() para el objeto (o None); qty_hist: [{"day", "qty", "t"}] de daily.
    Manda la demanda de la API con confianza media o alta; si no, lo que baja cada día lo publicado (la
    misma cifra que usa el plan, oroboros_plan.daily_drops, con al menos 3 datos y alguna bajada); si tampoco, la demanda
    con confianza baja."""
    from oroboros_plan import daily_drops
    if dm_item and dm_item["conf"] in ("media", "alta"):
        return dm_item["per_day"], dm_item["conf"]
    drops = daily_drops(qty_hist)
    if len(drops) >= 3 and sum(drops) > 0:      # sin ninguna bajada no dice nada (se repone tanto como se vende)
        return sum(drops) / len(drops), "bajadas"
    if dm_item:
        return dm_item["per_day"], "baja"
    return None, None


OUTLIER_X = 3          # un día a más del triple (o menos de un tercio) de la mediana del objeto es un dato suelto
OUTLIER_MIN_DAYS = 5   # con menos días no hay mediana con la que comparar


def drop_outliers(rows):
    """Quita los días con un valor de mercado absurdo frente a la mediana del objeto (p. ej. 4/12: un dato de
    Auctionator del 14/11 a 99s 90c en un jarabe que va de 6s a 16s salía como máximo y como barra de su semana).
    El último día no se quita nunca: es el precio de ahora."""
    if len(rows) < OUTLIER_MIN_DAYS:
        return rows
    import statistics
    med = statistics.median(r[1] for r in rows)
    if med <= 0:
        return rows
    # el último día se queda siempre: es el precio de ahora, aunque acabe de saltar
    return [r for r in rows[:-1] if med / OUTLIER_X <= r[1] <= med * OUTLIER_X] + rows[-1:]


def _usual_of(rows, today):
    """Media de los últimos 7 días de las filas (ya sin datos sueltos ni valores vacíos), o None.
    Es la única cuenta del precio habitual: la usan la cadena de item_summary y price_inputs."""
    days = {datetime.date.fromisoformat(r[0]): r[1] for r in rows}
    return _mean([v for d, v in days.items() if today - datetime.timedelta(days=6) <= d <= today])


def usual7(rows, today):
    """Precio habitual: media de los últimos 7 días de daily.mv (tras quitar los datos sueltos), en cobre entero, o None.
    rows: [(día 'AAAA-MM-DD', mv, …)] ordenadas por día. Es el entero que lleva el segundo campo de la cadena de
    item_summary (mismo filtrado, una sola vez, y mismo redondeo)."""
    u = _usual_of(drop_outliers([r for r in rows if r[1] is not None]), today)
    return None if u is None else int(_r(u))


def price_inputs(con, market_id, house, today):
    """{objeto: (precio habitual, ventas por hora)} de los objetos con daily en los últimos 7 días.
    Ventas por hora = vendidas al día / 24 solo con fuente «alta» o «media» (sold_estimate); si no, 0."""
    import oroboros_api
    first = (today - datetime.timedelta(days=6)).isoformat()
    dm = oroboros_api.demand(con, house) if house is not None else {}
    dm_items = (dm.get("items") or {}) if dm.get("house_ok") else {}
    out = {}
    for item in [r[0] for r in con.execute(
            "SELECT DISTINCT item_id FROM daily WHERE market_id=? AND day >= ? ORDER BY item_id", (market_id, first))]:
        full = con.execute("SELECT day, mv, min_low, min_high, qty_max, t FROM daily WHERE market_id=? AND item_id=? ORDER BY day",
                           (market_id, item)).fetchall()
        usual = usual7([r[:4] for r in full], today)
        if usual is None:
            continue
        sold, src = sold_estimate(dm_items.get(item), [{"day": r[0], "qty": r[4], "t": r[5]} for r in full[-15:]])
        out[item] = (usual, sold / 24 if sold and src in ("alta", "media") else 0.0)
    return out


def item_summary(rows, bands, today, sold=None, src=None):
    """rows: [(día 'AAAA-MM-DD', mv, min_low, min_high)] ordenadas por día. Devuelve la cadena o None
    si no hay datos en los últimos 90 días."""
    rows = drop_outliers([r for r in rows if r[1] is not None])
    if not rows:
        return None
    days = {datetime.date.fromisoformat(r[0]): r[1] for r in rows}
    if max(days) < today - datetime.timedelta(days=ACTIVE_DAYS - 1):
        return None
    last = max(days)
    since = lambda n: [v for d, v in days.items() if today - datetime.timedelta(days=n - 1) <= d <= today]
    lo_d = min(days, key=lambda d: (days[d], d))
    hi_d = max(days, key=lambda d: (days[d], -d.toordinal()))
    sell = cheap = None
    if bands:
        import oroboros_hours
        s = oroboros_hours.summary(bands)
        if s:
            if s["avg_rate"] and s["sell_rate"] >= s["avg_rate"] * (1 + HOUR_MIN_DIFF):
                sell = s["sell_band"]
            if s["cheap_band"] is not None and (s["cheap_pct"] or 0) >= HOUR_MIN_DIFF:
                cheap = s["cheap_band"]
    weeks = []
    for k in range(12, -1, -1):
        y, w, _ = (today - datetime.timedelta(weeks=k)).isocalendar()
        weeks.append(_r(_mean([v for d, v in days.items() if d.isocalendar()[:2] == (y, w)])))
    daily = [_r(days.get(today - datetime.timedelta(days=k))) for k in range(13, -1, -1)]
    fields = [_r(days[last]), _r(_usual_of(rows, today)), _r(_mean(since(30))), _r(_mean(since(90))),
              _r(days[lo_d]), lo_d.strftime("%Y%m%d"), _r(days[hi_d]), hi_d.strftime("%Y%m%d"),
              "" if sell is None else str(sell), "" if cheap is None else str(cheap),
              ",".join(weeks), ",".join(daily), last.strftime("%Y%m%d")]
    if sold is not None:            # sin API, la cadena queda como antes (13 campos)
        fields.append(_sold_txt(sold))
        if src:
            fields.append(src)
    return ";".join(fields)


def lua_str(s):
    out = []
    for ch in str(s):
        o = ord(ch)
        if ch in '"\\':
            out.append("\\" + ch)
        elif 32 <= o < 127:
            out.append(ch)
        else:
            out.extend(f"\\{b:03d}" for b in ch.encode("utf-8"))
    return '"' + "".join(out) + '"'


def write_resumen(archive_path, out_path, today=None, uses=None):
    """Escribe Resumen.lua con un apartado por mercado. uses (opcional, de ProfessionDB):
    {itemID: [(profesión, recetas)]} → qué profesiones usan cada componente. Devuelve {"items": n, "bytes": tamaño}."""
    import oroboros_hours
    import oroboros_api
    today = today or datetime.date.today()
    con = sqlite3.connect(archive_path)
    since = (today - datetime.timedelta(days=ACTIVE_DAYS - 1)).isoformat()
    lines = [f"-- Generado por tools/oroboros_summary.py el {datetime.datetime.now():%d/%m/%Y %H:%M}. No editar.",
             f"OroborosResumen = {{ v = 1, t = {int(time.time())},"]
    # hasta qué escaneo está archivado cada mercado: el addon cuenta como «sin exportar» solo los posteriores
    archived = con.execute("""SELECT m.key, MAX(s.t) FROM scans s JOIN markets m USING (market_id)
                              GROUP BY m.key""").fetchall()
    lines.append("archived = { " + "".join(f"[{lua_str(k)}] = {int(t)}, " for k, t in archived if t) + "},")
    if uses:
        lines.append("uses = {")
        for item, profs in sorted(uses.items()):
            lines.append(f"[{int(item)}] = {lua_str(', '.join(f'{p} ({k})' for p, k in profs))},")
        lines.append("},")
    lines.append("markets = {")
    n = 0
    # solo los mercados con datos del juego (escaneos o histórico del addon/Auctionator): el addon lee el de tus
    # personajes y, para comparar, Aguasnegras de tu reino (<reino>-Neutral); la Horda de la API no se usa en el juego
    game = {r[0] for r in con.execute("SELECT DISTINCT market_id FROM scans")} |            {r[0] for r in con.execute("SELECT DISTINCT market_id FROM daily WHERE src != 'api'")}
    all_markets = con.execute("SELECT market_id, key FROM markets ORDER BY key").fetchall()
    realms = {k.rsplit("-", 1)[0] for m, k in all_markets if m in game and "-" in k}
    game |= {m for m, k in all_markets if "-" in k and k.rsplit("-", 1)[1] == "Neutral" and k.rsplit("-", 1)[0] in realms}
    game_keys = []
    for mid, key in all_markets:
        if mid not in game:
            continue
        game_keys.append(key)
        hours = oroboros_hours.analyze(archive_path, key)
        house = oroboros_api.house_for_market(con, key)
        # vendidas al día: ver sold_estimate. No se extrapola lo medido por la API en pocas horas
        # (4/12: 26 585 paños al día con una sola foto)
        dm = oroboros_api.demand(con, house) if house is not None else {}
        dm_items = (dm.get("items") or {}) if dm.get("house_ok") else {}
        active = [r[0] for r in con.execute(
            "SELECT DISTINCT item_id FROM daily WHERE market_id=? AND day >= ? ORDER BY item_id", (mid, since))]
        lines.append(f"[{lua_str(key)}] = {{")
        for item in active:
            full = con.execute("SELECT day, mv, min_low, min_high, qty_max, t FROM daily WHERE market_id=? AND item_id=? ORDER BY day",
                               (mid, item)).fetchall()
            rows = [r[:4] for r in full]
            sold, src = sold_estimate(dm_items.get(item), [{"day": r[0], "qty": r[4], "t": r[5]} for r in full[-15:]])
            s = item_summary(rows, hours.get(item), today, sold, src)
            if s:
                lines.append(f"[{int(item)}] = {lua_str(s)},")
                n += 1
        lines.append("},")
    lines.append("},")
    # vaciadas (docs/vaciadas.md): cuándo se llevan lo barato, hasta dónde sube y a qué precio poner la orden
    import oroboros_vaciadas
    lines.append("vaciadas = {")
    for mid, key in all_markets:
        house = oroboros_api.house_for_market(con, key) if key in game_keys else None
        if house is None:
            continue
        vs = oroboros_vaciadas.summary(con, mid, house, time.mktime(today.timetuple()) + 86399)
        lines.append(f"[{lua_str(key)}] = {{ " + "".join(
            f"[{int(i)}] = {lua_str(oroboros_vaciadas.to_string(d))}, " for i, d in sorted(vs.items())) + "},")
    lines.append("},")
    lines.append("cebos = {")
    for key, c in sorted(oroboros_cebos.snapshot(con, today, only=set(game_keys)).items()):
        if key not in game_keys:
            continue
        its = sorted((i, d) for i, d in c["items"].items() if d["units"] > 0)
        lines.append(f"[{lua_str(key)}] = {{ t = {c['t']},")
        lines.append("  items = { " + "".join(
            f"[{int(i)}] = {lua_str('%d;%d;%d;%d;%d' % (d['muro'], d['cebo_min'], d['cebo_max'], d['units'], d['ahorro']))}, "
            for i, d in its) + "},")
        lines.append("  freq = { " + "".join(f"[{int(i)}] = {oroboros_cebos.pct(f)}, " for i, f in sorted(c["freq"].items())) + "},")
        lines.append("},")
    lines.append("},")
    lines.append("}")
    con.close()
    text = "\n".join(lines) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return {"items": n, "bytes": len(text.encode("utf-8"))}


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive")
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args()
    r = write_resumen(a.archive, a.out)
    print(f"Resumen → {os.path.abspath(a.out)}: {r['items']} objetos, {r['bytes'] / 1024:.0f} KB.")


if __name__ == "__main__":
    main()
