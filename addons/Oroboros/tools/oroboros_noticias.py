"""
Oroboros — avisos oficiales de Blizzard sobre WoW Forever (docs/planes/2026-12-17-eventos.md).

Lee el canal RSS de avisos que publica Warcraft Tavern (25 avisos, unos 3 días, todos los WoW mezclados),
se queda con los de Forever y los guarda en el archivo. Solo avisa: los textos llegan cortados, así que
qué objetos mueve cada noticia lo decide una persona y se apunta en catalog.json.

Lo usa el panel, como mucho una vez por hora. A mano: python tools/oroboros_noticias.py
"""
import calendar
import email.utils
import html
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

import oroboros_archive

FEED = "https://blue-tracker.warcrafttavern.com/rss/all"
HOSTS = ("warcrafttavern.com", "blizzard.com", "battle.net")      # los únicos enlaces que se guardan
MAX_BYTES = 2_000_000
EVERY = 50 * 60            # segundos entre lecturas
KEEP = 90 * 86400
# palabras que suelen acompañar a lo que cambia lo que la gente compra
MARK = re.compile(r"consum|craft|profession|recipe|reagent|material|auction|econom|vendor|drop rate|herb|mining|flask|"
                  r"elixir|potion|enchant|raid|dungeon|hardcore|holiday|festival|feast|darkmoon|turn[- ]?in|redeem|"
                  r"season|goes live|hotfix|patch \d", re.I)
MONTHS = re.compile(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", re.I)


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "rss-reader/1.0", "Accept": "application/rss+xml, application/xml"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(MAX_BYTES + 1)


def _link_ok(url):
    m = re.match(r"https://([a-z0-9.-]+)(?:/|$)", url or "", re.I)
    return bool(m) and any(m.group(1).lower() == h or m.group(1).lower().endswith("." + h) for h in HOSTS)


def parse(raw):
    """Avisos de Forever del RSS: [{guid, t, title, link, text, region, mark}]. ValueError si no es un RSS normal."""
    if len(raw) > MAX_BYTES:
        raise ValueError("el canal pesa demasiado")
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("el canal trae un DOCTYPE, que un RSS no necesita")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise ValueError(f"el canal no se entiende: {e}") from None
    out = []
    for it in root.iter("item"):
        f = {k: (it.findtext(k) or "").strip() for k in ("title", "link", "description", "guid", "category", "pubDate")}
        # los avisos del servidor de pruebas mezclan versiones y no siempre lo dicen en el título
        about = f["title"] + (f["description"] if "/blue-tracker/ptr/" in f["link"] else "")
        if not ("/blue-tracker/forever/" in f["link"] or "forever" in about.lower()) or not _link_ok(f["link"]):
            continue
        when = email.utils.parsedate_tz(f["pubDate"])
        if not f["title"] or not when:
            continue
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", f["description"]))).strip()
        out.append({"guid": f["guid"] or f["link"], "t": calendar.timegm(when[:6]) - (when[9] or 0), "title": f["title"][:200],
                    "link": f["link"], "text": text[:400], "region": f["category"],
                    "mark": bool(MARK.search(f["title"] + " " + text))})
    return out


def save(con, rows, now):
    """Guarda los nuevos y borra los de hace más de 90 días. Devuelve cuántos son nuevos.
    La clave lleva el título: Blizzard reutiliza el mismo hilo para los parches de cada día."""
    n = 0
    for r in rows:
        n += con.execute("INSERT OR IGNORE INTO news (guid, title, t, link, text, region, mark) VALUES (?,?,?,?,?,?,?)",
                         (r["guid"], r["title"], r["t"], r["link"], r["text"], r["region"], int(r["mark"]))).rowcount
    con.execute("DELETE FROM news WHERE t < ?", (now - KEEP,))
    con.commit()
    return n


def _same(title):
    """El mismo aviso en las dos regiones: cambia el orden de la fecha («December 16» / «16 December»)."""
    return tuple(sorted(re.findall(r"\w+", MONTHS.sub(lambda m: m.group(0)[:3], title.lower()))))


def latest(con, limit=12):
    """Los últimos avisos, sin repetir el europeo y el americano (gana el europeo)."""
    seen, out = {}, []
    for t, title, link, text, region, mark in con.execute(
            "SELECT t, title, link, text, region, mark FROM news ORDER BY t DESC, guid"):
        k = _same(title)
        row = {"t": t, "title": title, "link": link, "text": text, "region": region, "mark": bool(mark)}
        if k in seen and abs(out[seen[k]]["t"] - t) < 2 * 86400:
            if region == "eu" and out[seen[k]]["region"] != "eu":
                out[seen[k]] = row
            continue
        seen[k] = len(out)
        out.append(row)
    return out[:limit]


def update(archive, fetch=_fetch, now=None, log=lambda *a: None, every=EVERY):
    """Lee el canal si toca. Nunca lanza un error: las noticias no pueden parar la descarga de la subasta.
    Devuelve los avisos nuevos, o None si no tocaba o ha fallado."""
    now = int(now or time.time())
    try:
        con = oroboros_archive.open_archive(archive)
        try:
            last = con.execute("SELECT value FROM meta WHERE key='news_try'").fetchone()
            if last and 0 <= now - int(last[0]) < every:
                return None
            con.execute("INSERT OR REPLACE INTO meta VALUES ('news_try', ?)", (str(now),))
            con.commit()                       # fuera de la transacción: la red no bloquea el archivo
            rows = parse(fetch(FEED))
            n = save(con, rows, now)
            con.execute("INSERT OR REPLACE INTO meta VALUES ('news_ok', ?)", (str(now),))
            con.commit()
        finally:
            con.close()
    except Exception as e:
        log(f"noticias: {type(e).__name__}: {e}"[:200])
        return None
    if n:
        log(f"noticias: {n} avisos nuevos de Forever")
    return n


def status(con):
    """Para la página: los avisos y cuándo se leyó bien el canal por última vez."""
    r = con.execute("SELECT value FROM meta WHERE key='news_ok'").fetchone()
    return {"items": latest(con), "ok_t": int(r[0]) if r else None}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "work", "archivo.sqlite")
    update(path, log=print, every=0)
    c = oroboros_archive.open_archive(path)
    for x in latest(c, 40):
        print(time.strftime("%d/%m %H:%M", time.localtime(x["t"])), "*" if x["mark"] else " ", x["title"], "\n    ", x["link"])
    c.close()
