#!/usr/bin/env python3
"""
Oroboros: panel de escritorio (docs/planes/2026-11-23-api-blizzard.md, tarea 5).

Un solo programa que:
  1. descarga cada hora la subasta con la API de Blizzard (tools/oroboros_api.py) y, si hay foto nueva,
     regenera el plan y Resumen.lua (con --find, como el vigilante; si no, solo Resumen.lua);
  2. sirve en http://127.0.0.1:8737 (solo este PC) la página del plan con tres pestañas más:
     Inicio (ritmo de descarga, el juego y lo importante), Subasta (buscador, precio por casa, gráficas,
     franjas) y Ventas (lo más vendido y la calibración);
  3. abre una ventana propia con Edge en modo aplicación (o el navegador por defecto).
Una sola copia: abrirlo otra vez solo abre la ventana. Cerrar la ventana no para la descarga; se para
con el botón «Parar» del panel. Solo lee: nada actúa en el juego.

Uso:
  pythonw tools/oroboros_panel.py --find "F:/World of Warcraft/_forever_"
  python tools/oroboros_panel.py --sin-ventana          # solo descarga y servidor (para la tarea al iniciar sesión)
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oroboros_api as API  # noqa: E402
import oroboros_noticias  # noqa: E402

DEFAULT_PORT = 8737
DEFAULT_WORK = os.path.join(HERE, "..", "work")
TEMPLATE = os.path.join(HERE, "planner_ui.html")
MUTEX = r"Local\OroborosPanel"
LOG_FILE = None


def _log(*a):
    line = " ".join([time.strftime("[%d/%m %H:%M:%S]")] + [str(x) for x in a])
    print(line, flush=True)
    if LOG_FILE:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


# ----------------------------------------------------------------------
# Datos para la página (JSON). Todo lectura del archivo y del SQLite del plan.
# ----------------------------------------------------------------------
def _latest(con):
    return {h: t for h, t in con.execute("SELECT house, MAX(t) FROM api_snaps GROUP BY house")}


def estado(con, state):
    houses = []
    for h, name, fac, t, n, units, items in con.execute(
            """SELECT a.house, a.name, a.faction, s.t, s.auctions, s.units, s.items FROM api_houses a
               LEFT JOIN api_snaps s ON s.house = a.house AND s.t = (SELECT MAX(t) FROM api_snaps WHERE house = a.house)
               ORDER BY a.house"""):
        houses.append({"house": h, "name": name, "faction": fac, "t": t, "auctions": n, "units": units, "items": items})
    st = {k: v for k, v in (state or {}).items() if not callable(v)}
    return {"houses": houses, "state": st, "now": int(time.time())}


def _gaps(times, start, now):
    """Huecos sin foto (más de API.MAX_GAP entre dos fotos, o entre la última y ahora) dentro de [start, now].
    times: fotos ordenadas; puede llevar delante la última anterior a start. Sin ella, se cuenta desde start."""
    pts = list(times)
    if not pts or pts[0] > start:
        pts.insert(0, start)
    pts.append(now)
    return [[max(a, start), b] for a, b in zip(pts, pts[1:]) if b - a > API.MAX_GAP]


_JSON, _JSON_LOCK = {}, threading.Lock()


def _read_json(path):
    """El JSON de un archivo, sin volver a leerlo mientras no cambie (plan.json pesa 9 MB y se pide en cada
    repaso de Inicio). Lo devuelto es compartido: no se modifica."""
    st = os.stat(path)
    key = (st.st_mtime_ns, st.st_size)
    with _JSON_LOCK:
        hit = _JSON.get(path)
        if hit and hit[0] == key:
            return hit[1]
    with open(path, encoding="utf-8") as fh:
        val = json.load(fh)
    with _JSON_LOCK:
        _JSON[path] = (key, val)
    return val


class Memo:
    """Guarda lo que cuesta calcular (ventas, demanda, cebos) mientras los datos no cambien. Los datos de la subasta
    solo cambian con cada foto (una por hora): sin esto, cada clic en una pestaña rehacía cuentas de 6 a 17 segundos.
    El sello junta lo que hay guardado (fotos, escaneos, plan) y la hora en curso, porque las ventanas de «últimas
    24 horas» se mueven con el reloj. Solo lo usa el servidor; las funciones, sin memoria, calculan siempre."""
    def __init__(self, extra=()):
        self.data, self.locks, self.lock, self.extra = {}, {}, threading.Lock(), tuple(extra)

    def stamp(self, con):
        out = [int(time.time()) // 3600]
        for q in ("SELECT MAX(t), COUNT(*) FROM api_snaps", "SELECT MAX(t), COUNT(*) FROM scans"):
            try:
                out.append(tuple(con.execute(q).fetchone()))
            except sqlite3.OperationalError:
                out.append(None)
        for f in self.extra:                    # archivos de los que también depende (plan, listas de cebos)
            try:
                out.append(os.path.getmtime(f))
            except OSError:
                out.append(None)
        return tuple(out)

    def get(self, con, key, fn):
        st = self.stamp(con)
        with self.lock:
            hit = self.data.get(key)
            if hit and hit[0] == st:
                return hit[1]
            one = self.locks.setdefault(key, threading.Lock())
        with one:                               # dos peticiones a la vez: la segunda espera el resultado de la primera
            with self.lock:
                hit = self.data.get(key)
                if hit and hit[0] == st:
                    return hit[1]
            val = fn()
            with self.lock:
                self.data[key] = (st, val)
            return val

    def clear(self):
        with self.lock:
            self.data.clear()


def _memo(memo, con, key, fn):
    return memo.get(con, key, fn) if memo else fn()


def inicio(con, state, work_dir, sv_path=None, now=None, top=5, memo=None):
    """Pestaña Inicio: ritmo de descarga de la API (última foto, huecos de 24 h, próxima), el juego (último
    escaneo, último guardado, personajes) y lo importante (plan, lo más vendido en tu casa)."""
    now = int(now or time.time())
    start = now - 86400
    st = state or {}
    houses = []
    for h, name, fac in con.execute("SELECT house, name, faction FROM api_houses ORDER BY house").fetchall():
        prev = con.execute("SELECT MAX(t) FROM api_snaps WHERE house=? AND t < ?", (h, start)).fetchone()[0]
        ts = [r[0] for r in con.execute("SELECT t FROM api_snaps WHERE house=? AND t >= ? AND t <= ? ORDER BY t",
                                        (h, start, now))]
        last = con.execute("SELECT t, auctions FROM api_snaps WHERE house=? ORDER BY t DESC LIMIT 1", (h,)).fetchone()
        houses.append({"house": h, "name": name, "faction": fac, "t": last[0] if last else None,
                       "auctions": last[1] if last else None, "snaps24": len(ts),
                       "gaps": _gaps(([prev] if prev else []) + ts, start, now),
                       "mix": _memo(memo, con, ("mix", h), lambda h=h: API.move_mix(con, h, now))})
    api = {k: st.get(k) for k in ("busy", "error", "credentials", "next_run", "last_run")}
    api["houses"] = houses

    game = {"scan_t": None, "scan_items": None, "sv_t": None, "chars": []}
    try:
        r = con.execute("SELECT t, n_items FROM scans ORDER BY t DESC LIMIT 1").fetchone()
        if r:
            game["scan_t"], game["scan_items"] = r
    except sqlite3.OperationalError:
        pass
    if sv_path and os.path.exists(sv_path):
        game["sv_t"] = int(os.path.getmtime(sv_path))
    plan_db = os.path.join(work_dir, "oroboros.sqlite")
    if os.path.exists(plan_db):
        p = sqlite3.connect(plan_db, timeout=30)
        try:
            banks = {c: t for c, t in p.execute("SELECT char, MAX(t) FROM slots WHERE location='bank' GROUP BY char")}
            for c, money, lvl, cls, t in p.execute(
                    "SELECT char, money, level, class, t FROM characters ORDER BY money DESC"):
                game["chars"].append({"name": c.split("-")[0], "money": money, "level": lvl, "class": cls,
                                      "t": t, "bank_t": banks.get(c)})
        except sqlite3.OperationalError:
            pass
        finally:
            p.close()

    plan = None
    pj = os.path.join(work_dir, "plan.json")
    if os.path.exists(pj):
        try:
            pd = _read_json(pj)
            s = pd.get("summary") or {}
            if s:
                plan = {"generated": pd.get("generated"),
                        **{k: s.get(k) for k in ("profit", "investment", "gold", "stock_sale", "roi")}}
        except (OSError, ValueError):
            pass

    # lo más vendido (estimado) en las últimas 24 h de tu casa: la primera (la de tu facción, 111)
    topd = {"house": houses[0]["house"] if houses else None, "items": [], "calibrated": False}
    if houses:
        h = houses[0]["house"]
        rates, _ = _memo(memo, con, ("rates1", h), lambda: API.move_rates(con, h, now=now, days=1))
        last = houses[0]["t"]
        prices = {i: m for i, m in con.execute("SELECT item_id, min FROM api_item_hour WHERE house=? AND t=?", (h, last))}
        rows = [{"id": i, "sold": r["sold"], "min": prices.get(i), "value": r["sold"] * prices[i] if prices.get(i) else 0}
                for i, r in rates.items() if r["sold"] > 0]
        rows.sort(key=lambda x: -x["value"])
        rows = rows[:top]
        if rows:
            names = {i: (n, q) for i, n, q in con.execute(
                f"SELECT item_id, name, quality FROM items WHERE item_id IN ({','.join('?' * len(rows))})",
                [x["id"] for x in rows])}
            for x in rows:
                n, q = names.get(x["id"], (None, None))
                x["name"], x["quality"] = n or f"objeto {x['id']}", q
        topd["items"] = rows
        topd["calibrated"] = API.is_calibrated(con, h)
        dm = _memo(memo, con, ("demand", h), lambda: API.demand(con, h, now))
        topd["demand"] = {"days": dm["days"], "house_ok": dm["house_ok"], "turnover": dm["turnover"]}
        topd["calibration"] = _calib_saved(con, h)
    # gangas de la última foto de tu casa: lo que ha aparecido muy por debajo de su precio habitual
    try:
        gangas = (_memo(memo, con, ("bargains", houses[0]["house"]), lambda: API.bargains(con, houses[0]["house"], now=now))
                  if houses else {"t": None, "items": []})
    except sqlite3.OperationalError:
        gangas = {"t": None, "items": []}
    try:
        news = oroboros_noticias.status(con)
    except sqlite3.OperationalError:                   # archivo sin la tabla: aún no se ha leído el canal
        news = {"items": [], "ok_t": None}
    watch = vigilados(con, work_dir, houses[0]["house"] if houses else None)
    return {"now": now, "api": api, "game": game, "plan": plan, "top": topd, "bargains": gangas, "news": news,
            "watch": watch}


# ----------------------------------------------------------------------
# Vigilados: pergaminos a buen precio (la lista la hace el plan; aquí se pone al día con la última foto)
# ----------------------------------------------------------------------
def vigilados(con, work_dir, house=None):
    """La lista `watch` de plan.json con el precio de la última foto de la API de tu casa, si es más nueva
    que el plan. Devuelve {"t", "items"}; cada objeto lleva `hit` recalculado."""
    out = {"t": None, "items": []}
    try:
        w = (_read_json(os.path.join(work_dir, "plan.json")).get("watch") or {})
    except (OSError, ValueError):
        return out
    out["t"], items = w.get("t"), [dict(x) for x in w.get("items") or []]
    try:
        last = con.execute("SELECT MAX(t) FROM api_item_hour WHERE house=?", (house,)).fetchone()[0] if house else None
        if last and last > (out["t"] or 0):
            now = {i: (m, q) for i, m, q in con.execute(
                "SELECT item_id, min, qty FROM api_item_hour WHERE house=? AND t=?", (house, last))}
            for x in items:                       # lo que no sale en la foto ya no está a la venta
                x["price"], x["qty"] = now.get(x["item"], (None, 0))
                x["pay_units"] = int(-(-x["price"] // x["profit"])) if x["price"] and x.get("profit") else None
                x["hit"] = bool(x["price"] and x.get("target") and x["price"] <= x["target"])
            out["t"] = last
    except sqlite3.OperationalError:
        pass
    items.sort(key=lambda x: (not x["hit"], -(x.get("daily_profit") or 0)))
    out["items"] = items
    return out


def _oro(c):
    c = int(c or 0)
    return f"{c // 10000}g {c % 10000 // 100:02d}s" if c >= 10000 else f"{c // 100}s {c % 100:02d}c"


def toast(title, text, run=subprocess.run):
    """Notificación de Windows con PowerShell (sin instalar nada). En otros sistemas no hace nada."""
    if os.name != "nt":
        return False
    esc = lambda t: (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
                     .replace("'", "&apos;"))
    xml = f"<toast><visual><binding template='ToastGeneric'><text>{esc(title)}</text><text>{esc(text)}</text></binding></visual></toast>"
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null;"
          "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime] | Out-Null;"
          "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:ORO_TOAST);"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
          "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    try:
        run(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
            env=dict(os.environ, ORO_TOAST=xml), timeout=20, capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def avisar_vigilados(watch, state_path, notify=toast, log=_log):
    """Avisa una vez por objeto y precio: lo que está a su objetivo y no se había avisado, o ha bajado más.
    `state_path` guarda lo avisado ({objeto: precio}); lo que deja de estar a buen precio se olvida, para que
    vuelva a avisar si reaparece. Devuelve los objetos avisados."""
    try:
        with open(state_path, encoding="utf-8") as fh:
            seen = {int(k): v for k, v in json.load(fh).items()}
    except (OSError, ValueError):
        seen = {}
    hits = [x for x in watch.get("items") or [] if x.get("hit")]
    new = [x for x in hits if x["item"] not in seen or x["price"] < seen[x["item"]]]
    state = {x["item"]: min(x["price"], seen.get(x["item"], x["price"])) for x in hits}
    if state != seen:
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
    if new:
        b = new[0]
        title = (f"Oroboros: {b['name']} a {_oro(b['price'])}" if len(new) == 1
                 else f"Oroboros: {len(new)} vigilados a buen precio")
        text = "; ".join(f"{x['name']} {_oro(x['price'])} (objetivo {_oro(x['target'])})" for x in new[:3])
        if len(new) > 3:
            text += f" y {len(new) - 3} más"
        log("vigilados:", title, "|", text)
        notify(title, text)
    return [x["item"] for x in new]


def buscar(con, q, limit=40):
    q = (q or "").strip()
    latest = _latest(con)
    if q.isdigit():
        ids = [int(q)]
    elif len(q) >= 2:
        ids = [r[0] for r in con.execute(
            "SELECT item_id FROM items WHERE name LIKE ? ORDER BY length(name), name LIMIT ?", (f"%{q}%", limit))]
    else:
        ids = []
    names = {r[0]: (r[1], r[2]) for r in con.execute(
        f"SELECT item_id, name, quality FROM items WHERE item_id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
    out = []
    for i in ids:
        prices = {}
        for h, t in latest.items():
            r = con.execute("SELECT min FROM api_item_hour WHERE house=? AND t=? AND item_id=?", (h, t, i)).fetchone()
            if r and r[0] is not None:
                prices[str(h)] = r[0]
        name, qual = names.get(i, (None, None))
        out.append({"id": i, "name": name or f"objeto {i}", "quality": qual, "prices": prices})
    return out


def objeto(con, plan_db, item, days=14):
    item = int(item)
    since = int(time.time()) - days * 86400
    r = con.execute("SELECT name, quality, vendor_sell FROM items WHERE item_id=?", (item,)).fetchone()
    out = {"id": item, "name": (r[0] if r and r[0] else f"objeto {item}"), "quality": r[1] if r else None,
           "vendor_sell": r[2] if r else None, "houses": {}, "inventory": [], "ledger": []}
    for h, name, fac, mid in con.execute("SELECT house, name, faction, market_id FROM api_houses ORDER BY house").fetchall():
        hourly = [list(x) for x in con.execute(
            """SELECT t, min, mv, qty, COALESCE(sold, 0) + COALESCE(partial, 0), expired, cancelled, new
               FROM api_item_hour WHERE house=? AND item_id=? AND t >= ? ORDER BY t""", (h, item, since))]
        daily = [list(x) for x in con.execute(
            "SELECT day, min_low, mv, qty_max, src FROM daily WHERE market_id=? AND item_id=? ORDER BY day", (mid, item))]
        rates, cov = API.move_rates(con, h, items=[item])
        bands = API.band_stats(con, h, [item]).get(item)
        out["houses"][str(h)] = {"name": name, "faction": fac, "hourly": hourly, "daily": daily,
                                 "rates": rates.get(item), "days": cov, "bands": bands or []}
    if plan_db and os.path.exists(plan_db):
        p = sqlite3.connect(plan_db)
        try:
            out["inventory"] = [list(x) for x in p.execute(
                "SELECT char, location, count FROM inventory WHERE item_id=? ORDER BY count DESC", (item,))]
            out["ledger"] = [list(x) for x in p.execute(
                "SELECT t, char, op, qty, unit, total FROM ledger WHERE item_id=? ORDER BY t DESC LIMIT 50", (item,))]
        except sqlite3.OperationalError:
            pass
        finally:
            p.close()
    return out


def ventas(con, days=7, top=60):
    latest = _latest(con)
    names = {}
    res = []
    for h, name, fac in con.execute("SELECT house, name, faction FROM api_houses ORDER BY house").fetchall():
        rates, cov = API.move_rates(con, h, days=days)
        prices = {r[0]: r[1] for r in con.execute(
            "SELECT item_id, min FROM api_item_hour WHERE house=? AND t=?", (h, latest.get(h)))} if h in latest else {}
        rows = []
        for i, r in rates.items():
            p = prices.get(i)
            rows.append({"id": i, **r, "min": p, "value": r["sold"] * p if p else None})
        rows.sort(key=lambda x: -(x["value"] or 0))
        rows = rows[:top]
        for x in rows:
            names.setdefault(x["id"], None)
        res.append({"house": h, "name": name, "faction": fac, "days": cov, "top": rows,
                    "calibration": _calib_saved(con, h)})
    ids = list(names)
    if ids:
        for i, n in con.execute(f"SELECT item_id, name FROM items WHERE item_id IN ({','.join('?' * len(ids))})", ids):
            names[i] = n
    for hh in res:
        for x in hh["top"]:
            x["name"] = names.get(x["id"]) or f"objeto {x['id']}"
    return {"houses": res}


def cebos(con, plan_db, now=None):
    """Pestaña Cebos: la foto de cebos de cada casa repartida como la ventana del juego (C.Rows): lista blanca
    entera (con muro en esa casa), el resto con cebo y la lista negra con cebo; cada bloque por ahorro y id."""
    import oroboros_cebos
    lists = {"blanca": set(), "negra": set()}
    if plan_db and os.path.exists(plan_db):
        p = sqlite3.connect(plan_db, timeout=30)
        try:
            for i, l in p.execute("SELECT item_id, lista FROM cebos_listas"):
                if l in lists:
                    lists[l].add(i)
        except sqlite3.OperationalError:
            pass
        finally:
            p.close()
    try:
        houses = con.execute("SELECT house, name, faction FROM api_houses ORDER BY house").fetchall()
    except sqlite3.OperationalError:               # el archivo no tiene tablas de la API: sin casas
        return {"now": int(now or time.time()), "houses": []}
    snap = oroboros_cebos.snapshot(con, always=lists["blanca"])
    by_house = {}
    for key in sorted(snap):
        by_house.setdefault(snap[key]["house"], snap[key])      # varias claves de mercado pueden compartir casa
    out = []
    ids = set()
    for h, name, fac in houses:
        s = by_house.get(h)
        if not s:
            continue
        rows = {"blanca": [], "resto": [], "negra": []}
        for i, d in s["items"].items():
            if i in lists["blanca"]:
                dest = "blanca"
            elif d["units"] <= 0:
                continue
            else:
                dest = "negra" if i in lists["negra"] else "resto"
            ids.add(i)
            rows[dest].append({"id": i, "name": None, "quality": None, "muro": d["muro"], "cebo_min": d["cebo_min"],
                               "cebo_max": d["cebo_max"], "units": d["units"], "ahorro": d["ahorro"], "freq": d["freq"]})
        for r in rows.values():
            r.sort(key=lambda x: (-(x["ahorro"] or 0), x["id"]))
        out.append({"house": h, "name": name, "faction": fac, "t": s["t"], **rows})
    names = {}
    if ids:
        for i, n, q in con.execute(f"SELECT item_id, name, quality FROM items WHERE item_id IN ({','.join('?' * len(ids))})", list(ids)):
            names[i] = (n, q)
    for hh in out:
        for r in hh["blanca"] + hh["resto"] + hh["negra"]:
            n, q = names.get(r["id"], (None, None))
            r["name"], r["quality"] = n or f"objeto {r['id']}", q
    return {"now": int(now or time.time()), "houses": out}


def vaciadas(con, now=None):
    """Pestaña Vaciadas (docs/vaciadas.md): por casa, los objetos con vaciadas, su orden de 24 h y cómo están ahora
    («curso»: un 20 % sobre su base; «barato»: un 10 % bajo el precio que compensa comprar). `mine`: lo que has
    sacado farmeando. Ordenado por lo que mueve una vaciada (unidades que se llevan × lo que sube)."""
    import oroboros_vaciadas as V
    now = int(now or time.time())
    try:
        houses = con.execute("SELECT house, name, faction, market_id FROM api_houses ORDER BY house").fetchall()
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='api_drain'").fetchone():
            houses = []
    except sqlite3.OperationalError:
        houses = []
    mine = set()
    for table in ("farm_gather", "farm_mobs"):
        try:
            for (items,) in con.execute(f"SELECT items FROM {table}"):
                mine.update(int(k) for k in (json.loads(items or "{}") or {}))
        except (sqlite3.OperationalError, ValueError):
            pass
    try:
        for (subs,) in con.execute("SELECT subs FROM farm_visits"):
            for s in (json.loads(subs or "{}") or {}).values():
                mine.update(int(k) for k in (s.get("items") or {}))
                for m in (s.get("mobs") or {}).values():
                    mine.update(int(k) for k in (m.get("items") or {}))
    except (sqlite3.OperationalError, ValueError, AttributeError):
        pass
    out, ids = [], set()
    for h, name, fac, mid in houses:
        t, live = API.latest_prices(con, h)
        rows = []
        for i, d in V.summary(con, mid, h, now, create=False).items():
            cur, mv = (live.get(i) or (None, None))[:2]
            state = None
            if cur and d["base"] > 0 and cur >= d["base"] * V.RISE:
                state = "curso"
            elif V.cheap(d, mv):
                state = "barato"
            ids.add(i)
            rows.append({"id": i, "now": cur, "state": state, "mine": i in mine, "base": d["base"], "order": d["order"],
                         "fill": d["fill"], "days": d["days"], "n": d["n"], "up": d["up"] - 1, "gone": d["gone"],
                         "q0": d["q0"], "wd": d["wd"], "band": d["band"], "last": d["last"], "buy": d["buy"],
                         "moves": d["gone"] * (d["order"] - d["base"])})
        rows.sort(key=lambda r: (-r["moves"], r["id"]))
        out.append({"house": h, "name": name, "faction": fac, "t": t, "rows": rows})
    names = {}
    if ids:
        ids = list(ids)
        for k in range(0, len(ids), 900):
            part = ids[k:k + 900]
            for i, n, q in con.execute(f"SELECT item_id, name, quality FROM items WHERE item_id IN ({','.join('?' * len(part))})", part):
                names[i] = (n, q)
    for hh in out:
        for r in hh["rows"]:
            n, q = names.get(r["id"], (None, None))
            r["name"], r["quality"] = n or f"objeto {r['id']}", q
    return {"now": now, "houses": out}


def _calib_saved(con, h):
    r = con.execute("SELECT value FROM meta WHERE key=?", (f"api_calibration_{h}",)).fetchone()
    try:
        return json.loads(r[0]) if r else None
    except ValueError:
        return None


def calibrar(archive, plan_db):
    con = sqlite3.connect(archive)
    houses = [r[0] for r in con.execute("SELECT house FROM api_houses ORDER BY house")]
    con.close()
    if not plan_db or not os.path.exists(plan_db):
        return [{"house": h, "error": "falta work/oroboros.sqlite (exporta tus datos del juego)",
                 "coverage": None, "outside": 0} for h in houses]
    return [API.calibrate(archive, plan_db, h) for h in houses]


def page_html(work_dir):
    """La página del plan con el plan incrustado (work/plan.json) y el modo panel activado."""
    with open(TEMPLATE, encoding="utf-8") as fh:
        tpl = fh.read()
    pj = os.path.join(work_dir, "plan.json")
    blob = "null"
    if os.path.exists(pj):
        with open(pj, encoding="utf-8") as fh:
            blob = json.dumps(json.load(fh), ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("/*__PLAN__*/null", blob).replace("/*__PANEL__*/false", "true")


# ----------------------------------------------------------------------
# Servidor
# ----------------------------------------------------------------------
def make_server(work_dir, port=DEFAULT_PORT, state=None, wake=None, archive=None, sv_path=None, farmeo=None, buscar_fondo=None,
                pathlab_run=None):
    """Servidor HTTP solo en 127.0.0.1. state: dict que comparte el hilo de descarga; wake(): descargar ya.
    farmeo: el Farmeo.lua del addon, que se reescribe al editar los mapas de farmeo."""
    import oroboros_mapas as MAPAS
    archive = archive or os.path.join(work_dir, "archivo.sqlite")
    plan_db = os.path.join(work_dir, "oroboros.sqlite")
    state = state if state is not None else {}
    API.open_api(archive).close()          # el esquema, una vez al arrancar

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):          # sin ruido en la consola
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else (
                json.dumps(body, ensure_ascii=False, default=str) if ctype.startswith("application/json") else body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _allowed(self, post=False):
            """Solo peticiones a 127.0.0.1/localhost con nuestro puerto (contra DNS rebinding) y, en los POST,
            desde nuestra propia página (contra webs que intenten parar el panel)."""
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if (self.headers.get("Host") or "") not in hosts:
                return False
            origin = self.headers.get("Origin")
            return not (post and origin and origin not in {f"http://{h}" for h in hosts})

        def _con(self):
            # solo lectura: no toca el esquema (eso pide escribir y chocaría con la descarga)
            return sqlite3.connect(archive, timeout=30)

        def do_GET(self):
            if not self._allowed():
                return self._send(403, {"error": "solo desde este PC"})
            u = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(u.query)
            try:
                if u.path in ("/", "/index.html"):
                    return self._send(200, page_html(work_dir), "text/html; charset=utf-8")
                if u.path == "/api/calibrar":
                    return self._send(200, calibrar(archive, plan_db))
                if u.path == "/api/mapas":
                    return self._send(200, MAPAS.mapas(work_dir, archive))
                m = re.fullmatch(r"/api/mapas/(\d+)", u.path)
                if m:
                    return self._send(200, MAPAS.mapa(work_dir, archive, int(m.group(1))))
                m = re.fullmatch(r"/api/mapas/(\d+)/suelo", u.path)
                if m:
                    f = os.path.join(work_dir, "mapas", f"{int(m.group(1))}_suelo.png")
                    if not os.path.exists(f):
                        return self._send(404, {"error": "sin suelo"})
                    with open(f, "rb") as fh:
                        return self._send(200, fh.read(), "image/png")
                m = re.fullmatch(r"/api/mapas/(\d+)/fondo", u.path)
                if m:
                    f = MAPAS.fondo(work_dir, int(m.group(1)))
                    if not f:
                        return self._send(404, {"error": "sin fondo"})
                    ext = os.path.splitext(f)[1].lower().lstrip(".")
                    with open(f, "rb") as fh:
                        return self._send(200, fh.read(), "image/" + ("jpeg" if ext in ("jpg", "jpeg") else ext))
                con = self._con()
                try:
                    if u.path == "/api/estado":
                        return self._send(200, estado(con, state))
                    if u.path == "/api/inicio":
                        return self._send(200, inicio(con, state, work_dir, sv_path=sv_path, memo=memo))
                    if u.path == "/api/buscar":
                        return self._send(200, buscar(con, (qs.get("q") or [""])[0]))
                    m = re.fullmatch(r"/api/objeto/(\d+)", u.path)
                    if m:
                        return self._send(200, objeto(con, plan_db, int(m.group(1))))
                    if u.path == "/api/cebos":
                        return self._send(200, memo.get(con, ("cebos",), lambda: cebos(con, plan_db)))
                    if u.path == "/api/vaciadas":
                        return self._send(200, memo.get(con, ("vaciadas",), lambda: vaciadas(con)))
                    if u.path == "/api/ventas":
                        dias = int((qs.get("dias") or ["7"])[0])
                        return self._send(200, memo.get(con, ("ventas", dias), lambda: ventas(con, dias)))
                finally:
                    con.close()
                self._send(404, {"error": "no existe"})
            except Exception as e:      # el panel no se cae por una consulta
                self._send(500, {"error": type(e).__name__, "detail": str(e)[:200]})

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            mf = re.fullmatch(r"/api/mapas/(\d+)/fondo(/caja|/quitar|/buscar)?", self.path)
            if n > (MAPAS.FONDO_MAX if mf and not mf.group(2) else 200000):
                self.close_connection = True
                return self._send(413, {"error": "demasiado grande"})
            body = self.rfile.read(n) if n else b""     # se lee siempre: rechazar sin leerlo corta la conexión
            if not self._allowed(post=True):
                return self._send(403, {"error": "solo desde la página del panel"})
            memo.clear()                # un POST puede cambiar lo guardado (calibración, listas): se recalcula
            if mf:
                # el fondo de un mapa: la captura (el cuerpo es la imagen), su encaje sobre el mapa, o quitarlo
                try:
                    mid = int(mf.group(1))
                    if mf.group(2) == "/quitar":
                        MAPAS.quitar_fondo(work_dir, mid)
                    elif mf.group(2) == "/buscar":
                        MAPAS.buscar_fondo(work_dir, mid, buscar_fondo)
                    elif mf.group(2) == "/caja":
                        MAPAS.guardar_caja(work_dir, mid, json.loads(body.decode("utf-8")))
                    else:
                        MAPAS.guardar_fondo(work_dir, mid, body)
                    return self._send(200, {"ok": True, "caja": MAPAS.caja(work_dir, mid)})
                except Exception as e:
                    return self._send(400, {"error": type(e).__name__, "detail": str(e)[:200]})
            m = re.fullmatch(r"/api/mapas/(\d+)/pathlab", self.path)
            if m:
                # importar de PathLab los caminos a pie y el suelo del mapa (tarda: un segundo por tramo)
                try:
                    wow = sv_path and re.split(r"[\\/]WTF[\\/]", sv_path)[0] or None
                    with mapas_lock:
                        return self._send(200, MAPAS.pathlab(work_dir, archive, int(m.group(1)), wow, farmeo, pathlab_run))
                except Exception as e:
                    return self._send(400, {"error": type(e).__name__, "detail": str(e)[:200]})
            m = re.fullmatch(r"/api/mapas/(\d+)(/probar)?", self.path)
            if m:
                # las ediciones de un mapa: /probar las calcula sin guardar; sin él, se guardan y van a Farmeo.lua
                try:
                    edits = json.loads(body.decode("utf-8") or "{}")
                    if m.group(2):
                        return self._send(200, MAPAS.mapa(work_dir, archive, int(m.group(1)), edits))
                    with mapas_lock:
                        return self._send(200, MAPAS.guardar(work_dir, archive, int(m.group(1)), edits, farmeo))
                except Exception as e:
                    return self._send(400, {"error": type(e).__name__, "detail": str(e)[:200]})
            if self.path == "/api/descargar":
                if wake:
                    wake()
                return self._send(200, {"ok": True})
            if self.path == "/api/parar":
                self._send(200, {"ok": True})
                state["stopping"] = True
                if callable(state.get("on_stop")):
                    state["on_stop"]()
                threading.Thread(target=srv.shutdown, daemon=True).start()
                return
            self._send(404, {"error": "no existe"})

    mapas_lock = threading.Lock()
    memo = Memo([plan_db])
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.memo = memo

    def warm():
        """Deja hechas las cuentas lentas de las pestañas, para que el primer clic tras cada foto no espere."""
        con = sqlite3.connect(archive, timeout=30)
        try:
            inicio(con, state, work_dir, sv_path=sv_path, memo=memo)
            memo.get(con, ("ventas", 7), lambda: ventas(con, 7))
            memo.get(con, ("cebos",), lambda: cebos(con, plan_db))
            memo.get(con, ("vaciadas",), lambda: vaciadas(con))
        finally:
            con.close()
    srv.warm = warm
    return srv


# ----------------------------------------------------------------------
# Descarga cada hora, en un hilo
# ----------------------------------------------------------------------
class Worker(threading.Thread):
    def __init__(self, work_dir, client, houses, realm, sv_path=None, resumen=None, log=_log, news=None):
        super().__init__(daemon=True)
        self.work_dir, self.client, self.houses, self.realm = work_dir, client, houses, realm
        self.sv_path, self.resumen, self.log = sv_path, resumen, log
        self.notify = toast           # las pruebas lo cambian: no sacan avisos de verdad
        self.news = news              # lee los avisos de Blizzard; None, sin ellos (las pruebas no usan la red)
        self.archive = os.path.join(work_dir, "archivo.sqlite")
        self.plan_db = os.path.join(work_dir, "oroboros.sqlite")
        self.wake_ev, self.stop_ev = threading.Event(), threading.Event()
        self.state = {"busy": False, "last_run": None, "next_run": None, "results": [], "error": None,
                      "credentials": client is not None}

    def wake(self):
        self.wake_ev.set()

    def stop(self):
        self.stop_ev.set()
        self.wake_ev.set()

    def step(self):
        """Una vuelta: noticias, descarga, mantenimiento y, si hay foto nueva, plan y Resumen.lua."""
        self.state["busy"] = True
        try:
            if self.news:
                self.news(self.archive, log=self.log)      # no lanza errores: si falla, lo demás sigue
            res = API.run_once(self.archive, self.client, self.houses, self.realm, log=self.log)
            API.maintenance(self.archive, self.client, log=self.log, plan_db=self.plan_db)
            if any(r["status"] == "nueva" for r in res):
                self.regenerate()
            self.watch_alert()
            self.state.update(results=res, last_run=int(time.time()), error=None)
            return res
        except Exception as e:
            self.state["error"] = f"{type(e).__name__}: {e}"[:300]
            self.log("error en la descarga:", self.state["error"])
            return []
        finally:
            self.state["busy"] = False

    def watch_alert(self):
        """Aviso de Windows por los vigilados a buen precio. No lanza errores: un aviso no para la descarga."""
        try:
            con = sqlite3.connect(self.archive, timeout=30)
            try:
                w = vigilados(con, self.work_dir, self.houses[0] if self.houses else None)
            finally:
                con.close()
            avisar_vigilados(w, os.path.join(self.work_dir, "vigilados.json"), notify=self.notify, log=self.log)
        except Exception as e:
            self.log("vigilados:", f"{type(e).__name__}: {e}"[:200])

    def regenerate(self):
        if self.sv_path and os.path.exists(self.sv_path):
            import azerothcore
            import oroboros_watch
            # con AzerothCore, como el lanzador: sin ella la página pierde «Por explorar» y Farmeo.lua se queda viejo
            ac_dir = os.path.join(HERE, "..", "work", "fuentes", "azerothcore")
            try:
                oroboros_watch.pipeline(self.sv_path, self.work_dir, self.resumen, log=self.log,
                                        ac_dir=ac_dir if azerothcore.available(ac_dir) else None)
                return
            except RuntimeError as e:
                self.log(str(e))
        import oroboros_summary
        r = oroboros_summary.write_resumen(self.archive, self.resumen or oroboros_summary.DEFAULT_OUT)
        self.log(f"Resumen.lua: {r['items']} objetos")

    def run(self):
        if self.client is None:
            self.state["error"] = "Faltan las credenciales (BNET_CLIENT_ID / BNET_CLIENT_SECRET o work/bnet.env)"
            return
        while not self.stop_ev.is_set():
            res = self.step()
            wait = API.wait_after(res, time.time()) if res else 300
            self.state["next_run"] = int(time.time() + wait)
            self.wake_ev.wait(wait)
            self.wake_ev.clear()


# ----------------------------------------------------------------------
# Ventana
# ----------------------------------------------------------------------
def find_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.exists(p):
                return p
    return shutil.which("msedge")


def open_window(url):
    edge = find_edge()
    if edge:
        subprocess.Popen([edge, f"--app={url}", "--window-size=1320,880"], close_fds=True)
    else:
        webbrowser.open(url)


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default=DEFAULT_WORK)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--casas", default=",".join(map(str, API.DEFAULT_HOUSES)))
    ap.add_argument("--reino", default=API.DEFAULT_REALM)
    ap.add_argument("--find", metavar="WOW_ROOT", help="carpeta de WoW: con ella, cada foto nueva regenera también el plan")
    ap.add_argument("--sin-ventana", action="store_true", help="no abrir la ventana (para arrancarlo al iniciar sesión)")
    ap.add_argument("--log", help="escribir lo que hace en este archivo (útil con pythonw, sin consola)")
    a = ap.parse_args()
    global LOG_FILE
    LOG_FILE = a.log
    work = os.path.normpath(a.work)
    url = f"http://127.0.0.1:{a.port}/"
    if os.name == "nt":
        from oroboros_launch import single_instance
        if not single_instance(MUTEX):
            if not a.sin_ventana:
                open_window(url)
            return
    sv = None
    if a.find:
        from oroboros_export import find_file
        sv = find_file(a.find)
    creds = API.load_creds(work)
    client = API.Client(creds, cache_dir=os.path.join(work, "api")) if creds else None
    worker = Worker(work, client, [int(x) for x in a.casas.split(",") if x.strip()], a.reino, sv_path=sv,
                    news=oroboros_noticias.update)
    worker.state["on_stop"] = worker.stop
    srv = make_server(work, a.port, worker.state, worker.wake, sv_path=sv,
                      farmeo=os.path.normpath(os.path.join(HERE, "..", "Oroboros", "Farmeo.lua")))
    worker.start()

    def warmer():           # tras cada foto (o al cambiar la hora) rehace las cuentas lentas, sin esperar al clic
        last = None
        while not worker.state.get("stopping"):
            try:
                if not worker.state.get("busy"):
                    con = sqlite3.connect(os.path.join(work, "archivo.sqlite"), timeout=30)
                    try:
                        st = srv.memo.stamp(con)
                    finally:
                        con.close()
                    if st != last:
                        srv.warm()
                        last = st
            except Exception as e:      # el panel no se cae por esto: el clic lo calculará
                _log(f"Cuentas de las pestañas: {type(e).__name__}: {e}")
            time.sleep(60)
    threading.Thread(target=warmer, daemon=True).start()
    _log(f"Panel en {url} (solo este PC). Descarga cada hora: {'sí' if client else 'no, faltan credenciales'}.")
    if not a.sin_ventana:
        open_window(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        worker.stop()
        _log("Panel parado.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _log(traceback.format_exc())
        raise
