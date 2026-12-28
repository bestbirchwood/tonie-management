#!/usr/bin/env python3
# Tonie Management – geschrieben von Claude (KI-Assistent von Anthropic). Lizenz: MIT, siehe LICENSE.
# Inoffiziell, nicht von der Boxine GmbH (tonies®). Nutzt die inoffizielle Bibliothek „tonie-api“.
"""Tonie Management: bespielt Kreativ-Tonies abends automatisch mit der nächsten Hörspielfolge aus einem Ordner.
Mehrere Kreativ-Tonies: jeder hat seinen eigenen Ordner, Plan, Uhrzeit und Verlauf.
Weboberfläche (Port 8095): Tonie auswählen, sehen was drauf ist, Plan ändern, aussetzen, pausieren.

Ordner (im Container /hoerspiele):
  /hoerspiele/<Name des Tonies>/   ← Folgen für diesen Tonie (wird automatisch zugeordnet)
  - jede Audiodatei (mp3, m4a, …) ist eine Folge
  - jeder Unterordner ist eine Folge; alle Audiodateien darin werden (sortiert) zu Kapiteln
  Alte Einrichtung (Folgen direkt in /hoerspiele) läuft unverändert weiter („Hauptordner“).

Podcasts (im Container /data/podcasts, je Abo ein Unterordner):
  Neue Folgen abonnierter Feeds werden automatisch geladen und beim nächsten Termin vor der geplanten
  Folge aufgespielt. Danach laufen sie im normalen Plan mit. Die Logik für Feeds steht in podcasts.py.

  python3 tonie_management.py                -> Dienst + Weboberfläche
  python3 tonie_management.py --jetzt NAME   -> sofort die nächste Folge auf den Tonie NAME spielen
  python3 tonie_management.py --liste        -> Pläne anzeigen
  python3 tonie_management.py --tonies       -> Kreativ-Tonies im Konto anzeigen
  python3 tonie_management.py --version      -> Version anzeigen
"""
import copy
import datetime as dt
import hashlib
import json
import os
import random
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import podcasts

VERSION = "1.2.0"
MAX_BODY = 64 * 1024

ROOT = os.environ.get("HOERSPIEL_DIR", "/hoerspiele")
ANZEIGE = os.environ.get("ORDNER_ANZEIGE", ROOT)          # Pfad, wie er auf dem Gastrechner heißt (nur zur Anzeige)
STATE = os.environ.get("STATE_FILE", "/data/stand.json")
CACHE = os.path.join(os.path.dirname(STATE) or ".", "dauer.json")
PORT = int(os.environ.get("PORT", "8095"))
TONIE_NAME = os.environ.get("TONIE_NAME", "").strip()      # nur noch für die Übernahme alter Einstellungen
MAX_MIN = float(os.environ.get("MAX_MINUTEN", "89"))       # Kreativ-Tonie fasst ca. 90 Minuten
AUDIO = (".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".flac", ".m4b")
HAUPT = "/"                                                # Folgen direkt im Hauptordner
CLOUD_ALLE_STUNDEN = 6
LOCK = threading.RLock()
RUN = {"busy": None, "msg": ""}                            # busy = ID des Tonies, der gerade bespielt wird
CLOUD = {"fehler": None}
PODCAST_DIR = os.environ.get("PODCAST_DIR", os.path.join(os.path.dirname(STATE) or ".", "podcasts"))
PODCAST_STUNDEN = float(os.environ.get("PODCAST_STUNDEN", "3"))   # so oft wird jeder Feed gefragt
MIN_MIN = float(os.environ.get("PODCAST_MIN_MINUTEN", "5"))         # kürzere Beiträge sind meist Ankündigungen
MAX_ABOS = 10                                                       # je Tonie
NEU_JE_PRUEFUNG = 5                                                 # mehr neue Folgen auf einmal: nur die neuesten
PODCAST_RUN = set()                                                 # Abos, die gerade geprüft werden


def log(msg):
    print(time.strftime("[%d.%m.%Y %H:%M:%S] ") + msg, flush=True)


def ordnername(name):
    """Ordnername zu einem Tonie-Namen (so legt ihn auch das Einrichtungsskript an)."""
    return (name or "").replace("/", "-").replace(":", "-").strip() or "Tonie"


# ---------------------------------------------------------------- Folgen & Dauer
_dcache = None


def dauer(path):
    global _dcache
    if _dcache is None:
        try:
            with open(CACHE, encoding="utf-8") as f:
                _dcache = json.load(f)
        except (OSError, ValueError):
            _dcache = {}
    try:
        st = os.stat(path)
    except OSError:
        return 0.0
    key = f"{path}|{int(st.st_mtime)}|{st.st_size}"
    if key in _dcache:
        return _dcache[key]
    sec = 0.0
    try:
        from mutagen import File
        m = File(path)
        # Nicht „if m“: eine Datei ohne Tags gilt sonst als leer und damit als defekt
        sec = float(m.info.length) if m is not None and m.info else 0.0
    except Exception:  # noqa
        pass
    _dcache[key] = sec
    try:
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(_dcache, f)
    except OSError:
        pass
    return sec


def unterordner():
    if not os.path.isdir(ROOT):
        return []
    return sorted((e for e in os.listdir(ROOT)
                   if not e.startswith((".", "_")) and os.path.isdir(os.path.join(ROOT, e))), key=str.casefold)


def folgen(ordner, ausnehmen=()):
    """{name: [dateien]} aller Folgen in einem Ordner."""
    base = ROOT if ordner == HAUPT else os.path.join(ROOT, ordner)
    out = {}
    if not os.path.isdir(base):
        return out
    for e in sorted(os.listdir(base), key=str.casefold):
        if e.startswith((".", "_")) or e in ausnehmen:
            continue
        p = os.path.join(base, e)
        if os.path.isfile(p) and e.lower().endswith(AUDIO):
            out[os.path.splitext(e)[0]] = [p]
        elif os.path.isdir(p):
            files = []
            for dp, _, fs in os.walk(p):
                files += [os.path.join(dp, f) for f in fs if f.lower().endswith(AUDIO) and not f.startswith(".")]
            if files:
                out[e] = sorted(files, key=str.casefold)
    return out


# ---------------------------------------------------------------- Stand
TONIE = {"name": "", "bild": None, "inhalt": [], "belegt_s": 0, "frei_s": None, "abgerufen": None, "fehlt": False,
         "ordner": None, "aktiv": False, "queue": [], "aus": [], "runde": [], "verlauf": [], "pause_bis": None,
         "uhrzeit": os.environ.get("UHRZEIT", "17:30"), "modus": os.environ.get("MODUS", "reihenfolge").lower(),
         "zuletzt": None, "datum": None, "auto": False}
PLAN_FELDER = ("queue", "aus", "runde", "verlauf", "pause_bis", "uhrzeit", "modus", "zuletzt", "datum")


def laden():
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    if "tonies" not in s:                       # alter Stand (nur ein Tonie) -> übernehmen, sobald Tonies bekannt
        alt = {k: s[k] for k in PLAN_FELDER if k in s}
        s = {"version": 2, "tonies": {}}
        if alt.get("queue") or alt.get("verlauf"):
            s["alt"] = alt
    s.setdefault("podcasts", {})
    for t in s["tonies"].values():
        if "auto" not in t:   # ältere Stände: automatisch zugeordnete Ordner erkennen, Automatik erst mal aus
            t["auto"] = t.get("ordner") not in (None, HAUPT) and t.get("ordner") == ordnername(t.get("name"))
            if t["auto"] and not t.get("verlauf"):
                t["aktiv"] = False
        for k, v in TONIE.items():
            t.setdefault(k, copy.deepcopy(v))
    return s


def speichern(s):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE)


def folgen_fuer(s, tid):
    """Folgen aus dem Ordner des Tonies plus die geladenen Folgen seiner Podcast-Abos."""
    t = s["tonies"][tid]
    if not t["ordner"]:
        return {}
    if t["ordner"] == HAUPT:  # Ordner anderer Tonies sind keine Folgen
        andere = {x["ordner"] for i, x in s["tonies"].items() if i != tid and x["ordner"] not in (None, HAUPT)}
        fl = folgen(HAUPT, andere)
    else:
        fl = folgen(t["ordner"])
    for name, dateien in podcast_folgen(s, tid).items():
        fl.setdefault(name, dateien)
    return fl


def podcast_folgen(s, tid):
    """{name: [datei]} aller geladenen Podcast-Folgen dieses Tonies."""
    out = {}
    for aid, a in s["podcasts"].items():
        ordner = os.path.join(PODCAST_DIR, aid)
        if a["tonie"] != tid or not os.path.isdir(ordner):
            continue
        for e in sorted(os.listdir(ordner), key=str.casefold):
            p = os.path.join(ordner, e)
            if not e.startswith((".", "_")) and e.lower().endswith(AUDIO) and os.path.isfile(p):
                out[os.path.splitext(e)[0]] = [p]
    return out


def abgleichen(t, fl):
    """Neue Dateien hinten anhängen, verschwundene entfernen."""
    t["queue"] = [n for n in t["queue"] if n in fl] + [n for n in fl if n not in t["queue"]]
    t["aus"] = [n for n in t["aus"] if n in fl]
    t["runde"] = [n for n in t["runde"] if n in fl]


def pausiert_am(t, d):
    p = t.get("pause_bis")
    return bool(p) and (p == "immer" or d.isoformat() <= p)


def naechster_termin(t, now=None):
    if not t["aktiv"] or not t["ordner"]:
        return None
    now = now or dt.datetime.now()
    h, m = (int(x) for x in t["uhrzeit"].split(":"))
    d = now.date()
    if t.get("datum") == d.isoformat() or now.time() >= dt.time(h, m):
        d += dt.timedelta(days=1)
    for _ in range(400):
        if not pausiert_am(t, d):
            return dt.datetime.combine(d, dt.time(h, m))
        d += dt.timedelta(days=1)
    return None


def plan(t, fl):
    """Liste mit Termin je Folge (in Queue-Reihenfolge)."""
    nt = naechster_termin(t)
    rows = []
    for n in t["queue"]:
        minuten = sum(dauer(f) for f in fl[n]) / 60
        zu_lang = minuten > MAX_MIN
        defekt = all(dauer(f) <= 0 for f in fl[n])        # leer/abgebrochen kopiert oder nicht lesbar
        row = {"name": n, "dateien": len(fl[n]), "minuten": round(minuten), "aus": n in t["aus"],
               "zu_lang": zu_lang, "defekt": defekt, "termin": None}
        if nt and not row["aus"] and not zu_lang and not defekt:
            row["termin"] = nt.date().isoformat()
            d = nt.date() + dt.timedelta(days=1)
            while pausiert_am(t, d):
                d += dt.timedelta(days=1)
            nt = dt.datetime.combine(d, nt.time())
        rows.append(row)
    return rows


# ---------------------------------------------------------------- Tonie-Cloud
def api():
    from tonie_api.api import TonieAPI
    user, pw = os.environ.get("TONIES_USER"), os.environ.get("TONIES_PASS")
    if not user or not pw:
        raise RuntimeError("TONIES_USER / TONIES_PASS fehlen in der .env-Datei.")
    return TonieAPI(user, pw)


def feld(o, *namen):
    for n in namen:
        v = o.get(n) if isinstance(o, dict) else getattr(o, n, None)
        if v is not None:
            return v
    return None


def tonie_info(t):
    inhalt = [{"titel": str(feld(c, "title", "name") or "?"), "sek": float(feld(c, "seconds", "duration") or 0)}
              for c in (feld(t, "chapters") or [])]
    belegt = feld(t, "secondsPresent", "seconds_present")
    frei = feld(t, "secondsRemaining", "seconds_remaining")
    return {"name": str(feld(t, "name") or "Kreativ-Tonie"), "bild": feld(t, "imageUrl", "image_url"),
            "inhalt": inhalt, "belegt_s": float(belegt if belegt is not None else sum(c["sek"] for c in inhalt)),
            "frei_s": float(frei) if frei is not None else None, "fehlt": False,
            "abgerufen": time.strftime("%Y-%m-%d %H:%M")}


def cloud_abrufen(a=None):
    """Kreativ-Tonies und ihren aktuellen Inhalt aus der Cloud holen."""
    try:
        a = a or api()
        ts = a.get_all_creative_tonies() or []
    except Exception as e:  # noqa
        CLOUD["fehler"] = str(e)[:300]
        raise
    CLOUD["fehler"] = None
    with LOCK:
        s = laden()
        ids = set()
        for t in ts:
            tid = str(feld(t, "id"))
            ids.add(tid)
            e = s["tonies"].setdefault(tid, copy.deepcopy(TONIE))
            e.update(tonie_info(t))
        for tid, e in s["tonies"].items():
            e["fehlt"] = tid not in ids
        # Einstellungen der alten Ein-Tonie-Version übernehmen (Folgen bleiben im Hauptordner)
        alt = s.pop("alt", None)
        if alt:
            ziel = [i for i, e in s["tonies"].items() if TONIE_NAME and e["name"].casefold() == TONIE_NAME.casefold()]
            if not ziel and len(ids) == 1:
                ziel = list(ids)
            if ziel:
                s["tonies"][ziel[0]].update(alt, ordner=HAUPT, aktiv=True)
                log(f"Bisherigen Plan auf „{s['tonies'][ziel[0]]['name']}“ übernommen.")
            else:
                s["alt"] = alt
        # Gleichnamigen Unterordner automatisch zuordnen – aber nur bei eindeutigem Namen.
        # Die Automatik bleibt aus, bis sie in der Weboberfläche eingeschaltet wird.
        subs = {d.casefold(): d for d in unterordner()}
        anzahl = {}
        for e in s["tonies"].values():
            if not e["fehlt"]:
                anzahl[ordnername(e["name"]).casefold()] = anzahl.get(ordnername(e["name"]).casefold(), 0) + 1
        for e in s["tonies"].values():
            if e["ordner"] is not None and not e.get("auto"):
                continue                                   # von Hand gewählt: nie ändern
            key = ordnername(e["name"]).casefold()
            ziel = subs.get(key) if anzahl.get(key) == 1 else None
            if e["ordner"] and ziel != e["ordner"]:
                # Tonie umbenannt: bisherigen Ordner samt Plan behalten, wenn schon Folgen darin liegen
                geteilt = sum(1 for x in s["tonies"].values() if x["ordner"] == e["ordner"]) > 1
                if not geteilt and folgen(e["ordner"]):
                    e["auto"] = False
                    log(f"„{e['name']}“ behält seinen Ordner „{e['ordner']}“ samt Plan.")
                    continue
            if ziel != e["ordner"]:
                if e["ordner"] is not None:
                    log(f"„{e['name']}“: leerer Ordner „{e['ordner']}“ passt nicht mehr – Zuordnung aufgehoben.")
                e.update(ordner=ziel, auto=ziel is not None, aktiv=False, queue=[], aus=[], runde=[])
                if ziel:
                    log(f"Ordner „{ziel}“ → „{e['name']}“ zugeordnet (Automatik noch aus).")
        s["cloud_abgerufen"] = time.strftime("%Y-%m-%d %H:%M")
        speichern(s)
    return ts


def verlauf(t, eintrag):
    t["verlauf"] = ([dict(zeit=time.strftime("%Y-%m-%d %H:%M"), **eintrag)] + t["verlauf"])[:60]


def aufspielen(tid, force=False):
    with LOCK:
        if RUN["busy"]:
            return
        RUN.update(busy=tid, msg="Wird aufgespielt …")
    name = None
    try:
        with LOCK:
            s = laden()
            t = s["tonies"].get(tid)
            if not t or not t["ordner"]:
                return
            fl = folgen_fuer(s, tid)
            abgleichen(t, fl)
            heute = dt.date.today()
            if not force and (t.get("datum") == heute.isoformat() or pausiert_am(t, heute) or not t["aktiv"]):
                return
            kandidaten = [n for n in t["queue"] if n not in t["aus"]
                          and 0 < sum(dauer(f) for f in fl[n]) / 60 <= MAX_MIN]
            if not kandidaten:
                log(f"„{t['name']}“: keine passende Folge vorhanden.")
                return
            name = kandidaten[0]
            dateien = fl[name]
        a = api()
        tonie = next((x for x in a.get_all_creative_tonies() if str(feld(x, "id")) == tid), None)
        if tonie is None:
            raise RuntimeError("Dieser Kreativ-Tonie ist nicht mehr im Konto.")
        log(f"Bespiele „{feld(tonie, 'name')}“ mit „{name}“ ({len(dateien)} Datei(en)) …")
        RUN["msg"] = f"Lade „{name}“ hoch …"
        a.clear_all_chapter_of_tonie(tonie)
        for i, f in enumerate(dateien, 1):
            RUN["msg"] = f"Lade „{name}“ hoch … ({i}/{len(dateien)})"
            titel = name if len(dateien) == 1 else f"{name} – {i:02d}"
            a.upload_file_to_tonie(tonie, f, titel[:100])
            log(f"  ✓ {os.path.basename(f)}")
        with LOCK:
            s = laden()
            t = s["tonies"][tid]
            abgleichen(t, folgen_fuer(s, tid))
            if name in t["queue"]:
                t["queue"].remove(name)
                t["queue"].append(name)
            t["runde"].append(name)
            aktive = [n for n in t["queue"] if n not in t["aus"]]
            if all(n in t["runde"] for n in aktive):
                t["runde"] = []
                if t["modus"] == "zufall":
                    random.shuffle(t["queue"])
                    if len(t["queue"]) > 1 and t["queue"][0] == name:
                        t["queue"].append(t["queue"].pop(0))
            t.update(zuletzt=name, datum=dt.date.today().isoformat())
            verlauf(t, {"name": name, "ok": True})
            speichern(s)
        log("Fertig. Die Toniebox lädt die Folge, sobald der Tonie aufgesetzt wird.")
        try:
            RUN["msg"] = "Inhalt wird abgerufen …"
            time.sleep(5)
            cloud_abrufen(a)
        except Exception:  # noqa
            pass
    except Exception as e:  # noqa
        traceback.print_exc()
        with LOCK:
            s = laden()
            if tid in s["tonies"]:
                verlauf(s["tonies"][tid], {"name": name or "–", "ok": False, "fehler": str(e)[:300]})
                speichern(s)
        raise
    finally:
        RUN.update(busy=None, msg="")


# ---------------------------------------------------------------- Podcast-Abos
def kennung(guid):
    """Kurze Kennung einer Folge, damit der Stand klein bleibt."""
    return hashlib.sha1(guid.encode("utf-8")).hexdigest()[:16]


def abo_anlegen(tid, url):
    """Feed prüfen und abonnieren. Bereits erschienene Folgen gelten als bekannt, geladen wird nur Neues."""
    url = (url or "").strip()
    if not url or len(url) > 500:
        raise ValueError("Bitte die Adresse des Podcast-Feeds eintragen.")
    aid = hashlib.sha1(f"{tid}|{url}".encode("utf-8")).hexdigest()[:10]
    with LOCK:
        s = laden()
        t = s["tonies"].get(tid)
        if not t:
            raise ValueError("Unbekannter Tonie.")
        if not t["ordner"]:
            raise ValueError("Bitte diesem Tonie zuerst einen Ordner zuordnen.")
        if aid in s["podcasts"]:
            raise ValueError("Diesen Podcast hat der Tonie schon abonniert.")
        if sum(1 for a in s["podcasts"].values() if a["tonie"] == tid) >= MAX_ABOS:
            raise ValueError(f"Mehr als {MAX_ABOS} Podcasts je Tonie gehen nicht.")
    titel, fl = podcasts.feed_lesen(podcasts.feed_laden(url))      # außerhalb der Sperre: kann dauern
    if not fl:
        raise ValueError("Der Feed enthält keine Folgen mit Audiodatei.")
    with LOCK:
        s = laden()
        s["podcasts"][aid] = {"tonie": tid, "url": url, "titel": titel, "aktiv": True,
                              "bekannt": [kennung(f["guid"]) for f in fl], "geprueft": time.time(),
                              "fehler": None, "zuletzt": None, "seit": dt.date.today().isoformat()}
        speichern(s)
    log(f"Podcast „{titel}“ für „{t['name']}“ abonniert ({len(fl)} bisherige Folgen werden nicht geladen).")


def neue_folgen_laden(aid, titel, neue):
    """Lädt neue Folgen eines Abos. Gibt (geladene Namen, erledigte Kennungen) zurück."""
    namen, erledigt = [], []
    for f in neue[:-NEU_JE_PRUEFUNG]:                 # Flut neuer Folgen: ältere überspringen
        erledigt.append(kennung(f["guid"]))
    for f in neue[-NEU_JE_PRUEFUNG:]:
        k = kennung(f["guid"])
        if f["sek"] is not None and not MIN_MIN * 60 <= f["sek"] <= MAX_MIN * 60:
            log(f"  Übersprungen (Länge passt nicht): {f['titel']}")
            erledigt.append(k)
            continue
        ordner = os.path.join(PODCAST_DIR, aid)
        os.makedirs(ordner, exist_ok=True)
        ziel = os.path.join(ordner, podcasts.dateiname(titel, f))
        if os.path.exists(ziel):                      # gleicher Titel am gleichen Tag
            stamm, ext = os.path.splitext(ziel)
            ziel = f"{stamm} {k[:6]}{ext}"
        log(f"  Lade „{f['titel']}“ …")
        podcasts.herunterladen(f, ziel)
        if not MIN_MIN * 60 <= dauer(ziel) <= MAX_MIN * 60:
            os.remove(ziel)                           # eigene, gerade geladene Datei
            log(f"  Übersprungen (zu kurz, zu lang oder nicht lesbar): {f['titel']}")
            erledigt.append(k)
            continue
        erledigt.append(k)
        namen.append(os.path.splitext(os.path.basename(ziel))[0])
    return namen, erledigt


def podcast_pruefen(aid):
    """Feed fragen, neue Folgen laden und im Plan des Tonies nach vorne holen."""
    with LOCK:
        s = laden()
        a = s["podcasts"].get(aid)
        if not a or aid in PODCAST_RUN:
            return
        PODCAST_RUN.add(aid)
        url, bekannt, titel = a["url"], set(a["bekannt"]), a["titel"]
    namen, erledigt, fehler = [], [], None
    try:
        titel, fl = podcasts.feed_lesen(podcasts.feed_laden(url))
        neue = [f for f in fl if kennung(f["guid"]) not in bekannt]
        if neue:
            log(f"Podcast „{titel}“: {len(neue)} neue Folge(n).")
            namen, erledigt = neue_folgen_laden(aid, titel, neue)
    except Exception as e:  # noqa
        fehler = str(e)[:300]
        log(f"Podcast „{titel}“: {fehler}")
    finally:
        with LOCK:
            s = laden()
            a = s["podcasts"].get(aid)
            if a:
                a["bekannt"] += [k for k in erledigt if k not in a["bekannt"]]
                a.update(titel=titel, geprueft=time.time(), fehler=fehler)
                t = s["tonies"].get(a["tonie"])
                if namen:
                    a["zuletzt"] = namen[-1]
                if t and namen:
                    abgleichen(t, folgen_fuer(s, a["tonie"]))
                    vorne = [n for n in namen if n in t["queue"]]     # älteste neue Folge zuerst
                    t["queue"] = vorne + [n for n in t["queue"] if n not in vorne]
                speichern(s)
            PODCAST_RUN.discard(aid)


def podcast_waechter():
    while True:
        try:
            for aid, a in laden()["podcasts"].items():
                if a["aktiv"] and time.time() - a.get("geprueft", 0) >= PODCAST_STUNDEN * 3600:
                    podcast_pruefen(aid)
        except Exception:  # noqa
            traceback.print_exc()
        time.sleep(60)


def abo_aendern(aid, aktiv):
    if not isinstance(aktiv, bool):
        raise ValueError("Ungültiger Wert.")
    with LOCK:
        s = laden()
        if aid not in s["podcasts"]:
            raise ValueError("Unbekanntes Abo.")
        s["podcasts"][aid]["aktiv"] = aktiv
        speichern(s)


def planer():
    log(f"Tonie Management läuft – Weboberfläche auf Port {PORT}.")
    naechster_versuch = {}
    letzter_abruf = 0.0
    while True:
        try:
            if time.time() - letzter_abruf > CLOUD_ALLE_STUNDEN * 3600:
                letzter_abruf = time.time()
                try:
                    cloud_abrufen()
                except Exception as e:  # noqa
                    log(f"Tonie-Cloud nicht erreichbar: {e}")
                    letzter_abruf = time.time() - CLOUD_ALLE_STUNDEN * 3600 + 900   # in 15 min erneut
            s = laden()
            now = dt.datetime.now()
            for tid, t in s["tonies"].items():
                if not t["aktiv"] or not t["ordner"] or t["fehlt"]:
                    continue
                h, m = (int(x) for x in t["uhrzeit"].split(":"))
                faellig = dt.datetime.combine(now.date(), dt.time(h, m))
                # fällig ab Uhrzeit, Nachholen bis 3 Stunden später
                if (faellig <= now < faellig + dt.timedelta(hours=3) and t.get("datum") != now.date().isoformat()
                        and not pausiert_am(t, now.date()) and time.time() >= naechster_versuch.get(tid, 0)):
                    try:
                        aufspielen(tid)
                        naechster_versuch.pop(tid, None)
                    except Exception:  # noqa
                        naechster_versuch[tid] = time.time() + 600
        except Exception:  # noqa
            traceback.print_exc()
        time.sleep(30)


# ---------------------------------------------------------------- Weboberfläche
def zustand(tid=None):
    with LOCK:
        s = laden()
        liste = []
        detail = None
        if tid not in s["tonies"]:
            aktive = [i for i, t in s["tonies"].items() if t["aktiv"]]
            tid = (aktive or list(s["tonies"]) or [None])[0]
        for i, t in sorted(s["tonies"].items(), key=lambda x: (x[1]["fehlt"], x[1]["name"].casefold())):
            fl = folgen_fuer(s, i)
            abgleichen(t, fl)
            p = plan(t, fl)
            nx = next((r for r in p if r["termin"]), None)
            liste.append({"id": i, "name": t["name"], "bild": t["bild"], "aktiv": t["aktiv"], "ordner": t["ordner"],
                          "fehlt": t["fehlt"], "uhrzeit": t["uhrzeit"], "pause_bis": t["pause_bis"],
                          "inhalt": [c["titel"] for c in t["inhalt"]], "belegt_min": round(t["belegt_s"] / 60),
                          "doppelt": sum(1 for x in s["tonies"].values() if x["name"] == t["name"] and not x["fehlt"]) > 1,
                          "naechste": nx and {"name": nx["name"], "termin": nx["termin"]}, "folgen": len(p)})
            if i == tid:
                nt = naechster_termin(t)
                detail = {k: t[k] for k in ("name", "bild", "inhalt", "belegt_s", "frei_s", "abgerufen", "fehlt",
                                            "ordner", "aktiv", "uhrzeit", "modus", "pause_bis", "zuletzt", "datum")}
                pf = podcast_folgen(s, i)
                for r in p:
                    r["podcast"] = r["name"] in pf
                detail.update(podcasts=[{"id": aid, "titel": a["titel"], "url": a["url"], "aktiv": a["aktiv"],
                                         "fehler": a["fehler"], "zuletzt": a["zuletzt"], "laeuft": aid in PODCAST_RUN,
                                         "geprueft": time.strftime("%Y-%m-%d %H:%M", time.localtime(a["geprueft"]))}
                                        for aid, a in s["podcasts"].items() if a["tonie"] == i])
                detail.update(id=i, plan=p, verlauf=t["verlauf"][:15], naechster=nt.isoformat() if nt else None,
                              pfad=ANZEIGE if t["ordner"] == HAUPT else os.path.join(ANZEIGE, t["ordner"] or ordnername(t["name"])))
        speichern(s)
        return {"tonies": liste, "t": detail, "ordner_liste": unterordner(), "wurzel": ANZEIGE,
                "busy": RUN["busy"], "msg": RUN["msg"], "cloud_fehler": CLOUD["fehler"],
                "cloud_abgerufen": s.get("cloud_abgerufen"), "alt_offen": bool(s.get("alt")),
                "max": MAX_MIN, "heute": dt.date.today().isoformat()}


def aendern(tid, fn):
    with LOCK:
        s = laden()
        if tid not in s["tonies"]:
            raise ValueError("Unbekannter Tonie.")
        t = s["tonies"][tid]
        abgleichen(t, folgen_fuer(s, tid))
        fn(t)
        speichern(s)


class Web(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' https: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self.send(200, HTML, "text/html; charset=utf-8")
        if u.path == "/api/zustand":
            tid = (parse_qs(u.query).get("t") or [None])[0]
            return self.send(200, json.dumps(zustand(tid), ensure_ascii=False))
        self.send(404, "{}")

    def fremd(self):
        """Schutz gegen fremde Webseiten (CSRF): Änderungen nur als JSON und nur von der eigenen Adresse."""
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return True
        origin = self.headers.get("Origin")
        return bool(origin) and urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower()

    def do_POST(self):
        if self.fremd():
            return self.send(403, json.dumps({"error": "Anfrage abgelehnt."}, ensure_ascii=False))
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            return self.send(413, json.dumps({"error": "Anfrage zu groß."}, ensure_ascii=False))
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            b = {}
        p, tid = self.path, b.get("tonie")
        try:
            if p == "/api/reihenfolge":
                neu = [x for x in b.get("queue", []) if isinstance(x, str)]
                aendern(tid, lambda t: t.update(queue=[x for x in neu if x in t["queue"]] +
                                                [x for x in t["queue"] if x not in neu]))
            elif p == "/api/aussetzen":
                nm = b.get("name")
                aendern(tid, lambda t: t["aus"].remove(nm) if nm in t["aus"] else t["aus"].append(nm))
            elif p == "/api/naechste":
                nm = b.get("name")
                aendern(tid, lambda t: t.update(queue=[nm] + [x for x in t["queue"] if x != nm])
                        if nm in t["queue"] else None)
            elif p == "/api/mischen":
                aendern(tid, lambda t: random.shuffle(t["queue"]))
            elif p == "/api/pause":
                bis = b.get("bis")
                if bis not in (None, "immer"):
                    dt.date.fromisoformat(bis)
                aendern(tid, lambda t: t.update(pause_bis=bis))
            elif p == "/api/einstellungen":
                uz, mo = b.get("uhrzeit"), b.get("modus")
                ordner, aktiv = b.get("ordner", "unverändert"), b.get("aktiv")
                if ordner not in ("unverändert", None, HAUPT) and ordner not in unterordner():
                    raise ValueError("Diesen Ordner gibt es nicht.")

                def f(t):
                    if uz:
                        h, m = (int(x) for x in uz.split(":"))
                        t["uhrzeit"] = f"{h:02d}:{m:02d}"
                    if mo in ("reihenfolge", "zufall"):
                        t["modus"] = mo
                    if ordner != "unverändert" and ordner != t["ordner"]:
                        t.update(ordner=ordner, queue=[], aus=[], runde=[])
                    if ordner != "unverändert":
                        t["auto"] = False
                    if isinstance(aktiv, bool):
                        t["aktiv"] = aktiv
                    if not t["ordner"]:
                        t["aktiv"] = False
                aendern(tid, f)
            elif p == "/api/podcast/neu":
                abo_anlegen(tid, b.get("url"))
            elif p == "/api/podcast/pruefen":
                aid = b.get("abo")
                if aid not in laden()["podcasts"]:
                    raise ValueError("Unbekanntes Abo.")
                threading.Thread(target=lambda: _sicher(podcast_pruefen, aid), daemon=True).start()
                time.sleep(0.3)
            elif p == "/api/podcast/aktiv":
                abo_aendern(b.get("abo"), b.get("aktiv"))
            elif p == "/api/tonies":
                cloud_abrufen()
            elif p == "/api/jetzt":
                if RUN["busy"]:
                    return self.send(409, json.dumps({"error": "Es wird gerade schon ein Tonie bespielt."}))
                threading.Thread(target=lambda: _sicher(aufspielen, tid, True), daemon=True).start()
                time.sleep(0.3)
            else:
                return self.send(404, "{}")
        except Exception as e:  # noqa
            return self.send(400, json.dumps({"error": str(e)}, ensure_ascii=False))
        self.send(200, json.dumps(zustand(tid), ensure_ascii=False))


def _sicher(fn, *a):
    try:
        fn(*a)
    except Exception:  # noqa
        pass


HTML = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tonie Management</title>
<style>
:root{--bg:#fff;--ink:#14182b;--muted:#4f5566;--line:#dde0e6;--hover:#f3f4f7;--accent:#b8342a;--accent-ink:#fff;--ok:#0b6e69;--warn:#b42318;--focus:#1e3fd6}
@media (prefers-color-scheme:dark){:root{--bg:#121417;--ink:#eef0f4;--muted:#a7adba;--line:#2c3038;--hover:#1c1f25;--accent:#ff7a66;--accent-ink:#14182b;--ok:#4fd1c5;--warn:#ff8a80;--focus:#8aa2ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:820px;margin:0 auto;padding:32px 20px 80px}
h1{font-size:1.75rem;line-height:1.2;margin:0 0 6px;letter-spacing:-.01em}
h2{font-size:1.125rem;margin:0 0 12px}
p{margin:0 0 12px}
.sub,.muted{color:var(--muted)}
.head{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;margin-bottom:24px}
section{border-top:1px solid var(--line);padding:24px 0}
button,input,select{font:inherit;color:var(--ink);min-height:44px}
button{cursor:pointer;border-radius:8px;border:1px solid var(--line);background:var(--bg);padding:8px 14px}
button:hover:not(:disabled){background:var(--hover)}
button.primary{background:var(--accent);border-color:var(--accent);color:var(--accent-ink);font-weight:600}
button.primary:hover:not(:disabled){filter:brightness(.92);background:var(--accent)}
button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
input,select{padding:8px 10px;border-radius:8px;border:1px solid var(--muted);background:var(--bg);max-width:100%}
input[type=checkbox]{min-height:0;width:22px;height:22px;margin:0;accent-color:var(--accent)}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.check{display:inline-flex;gap:10px;align-items:center;min-height:44px;cursor:pointer}
.tonies{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px;margin-bottom:8px}
.tn{display:flex;gap:12px;align-items:center;text-align:left;border:1px solid var(--line);border-radius:10px;padding:10px 12px;width:100%}
.tn.sel{border:2px solid var(--accent);padding:9px 11px}
.tn.fehlt{opacity:.55}
.tn img,.tn .ph{width:48px;height:48px;border-radius:50%;object-fit:cover;flex:none;background:var(--hover);display:grid;place-items:center;font-weight:700;color:var(--muted)}
.tn .t1{display:block;font-weight:650;line-height:1.3}
.tn .t2{display:block;color:var(--muted);line-height:1.4;margin-top:2px}
.note{border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:0 0 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.note.err{border-color:var(--warn);color:var(--warn)}
.next{font-size:1.375rem;font-weight:650;line-height:1.3;margin:0 0 4px}
.chap{display:grid;grid-template-columns:32px 1fr auto;gap:8px;padding:8px 0}
.chap+.chap{border-top:1px solid var(--line)}.chap .no,.chap .d{color:var(--muted);font-variant-numeric:tabular-nums}
.bar{height:8px;border-radius:4px;background:var(--line);overflow:hidden;margin:14px 0 6px}.bar i{display:block;height:100%;background:var(--accent)}
ol{list-style:none;margin:0;padding:0}
li.f{display:grid;grid-template-columns:110px 1fr auto;gap:12px;align-items:center;padding:12px 0;border-top:1px solid var(--line)}
li.f:first-child{border-top:0}
li.f.drag{opacity:.4}li.f.over{box-shadow:inset 0 3px 0 var(--accent)}
.date{font-variant-numeric:tabular-nums;color:var(--muted)}.date b{display:block;color:var(--ink)}
.date.today b{color:var(--accent)}
.nm{font-weight:600;word-break:break-word}
.warn{color:var(--warn)}.okc{color:var(--ok)}
.off .nm,.off .date{opacity:.55}.off .nm{text-decoration:line-through}
.acts{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}
.handle{cursor:grab;color:var(--muted);user-select:none;padding:0 6px;font-size:1.25rem}
.hist div{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-top:1px solid var(--line)}
.hist div:first-child{border-top:0}
.empty{color:var(--muted);padding:8px 0}
.pod{display:grid;grid-template-columns:1fr auto;gap:8px 16px;align-items:center;padding:12px 0;border-top:1px solid var(--line)}
.pod:first-of-type{border-top:0}
.feed{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.feed input{flex:1 1 280px;min-width:0}
code{font-size:.9375em;background:var(--hover);padding:1px 6px;border-radius:4px;word-break:break-all}
.form{display:grid;grid-template-columns:160px minmax(0,1fr);gap:12px 16px;align-items:center}.form>*{min-width:0}
@media (max-width:560px){main{padding:24px 16px 64px}li.f,.pod{grid-template-columns:1fr}.acts{display:grid;grid-template-columns:1fr 1fr}.handle{display:none}
  .form{grid-template-columns:1fr;gap:4px}.form>label:not(.check){margin-top:12px}}
</style></head><body><main>
<div class="head"><div><h1>Tonie Management</h1><p class="sub" id="sub"></p></div>
  <button id="abrufen" title="Tonies und ihren Inhalt aus der Tonie-Cloud neu laden">Tonies abrufen</button></div>
<div class="note err" id="cloudErr" role="alert" style="display:none"></div>
<div class="tonies" id="tonies"></div>
<div id="detail"></div>
</main>
<script>
const $=s=>document.querySelector(s), esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let Z=null, T=null, dragName=null, DIRTY=null, FEED='', SEL=decodeURIComponent(location.hash.slice(1))||null;
try{ SEL=SEL||localStorage.getItem('tonie'); }catch(e){}
async function api(p,b){const r=await fetch(p,b?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tonie:SEL,...b})}:{});
  const j=await r.json().catch(()=>({})); if(!r.ok){alert(j.error||'Fehler');throw 0;} return j;}
const WT=['So','Mo','Di','Mi','Do','Fr','Sa'];
const mmss=s=>{s=Math.round(s||0);const m=Math.floor(s/60);return m>=60?`${Math.floor(m/60)}:${String(m%60).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`:`${m}:${String(s%60).padStart(2,'0')}`};
function tag(iso){ if(!iso) return ''; const d=new Date(iso+'T12:00'), h=new Date(Z.heute+'T12:00'), diff=Math.round((d-h)/864e5);
  const lab=diff===0?'Heute':diff===1?'Morgen':WT[d.getDay()]; return `<b>${lab}</b> ${d.getDate()}.${d.getMonth()+1}.`; }
const tagKurz=iso=>tag(iso).replace(/<\/?b>/g,'').replace(' ',', ');
const dDE=iso=>new Date(iso+'T12:00').toLocaleDateString('de-DE');
const zeit=v=>new Date(v.replace(' ','T')).toLocaleString('de-DE',{weekday:'short',day:'numeric',month:'numeric',hour:'2-digit',minute:'2-digit'});
const ordnerLabel=o=>o==='/'?'Hauptordner (Folgen direkt im Hörspiel-Ordner)':o;
const initial=n=>{const c=(String(n||'').trim()[0]||'').toUpperCase(); return /^[\p{L}\p{N}]$/u.test(c)?c:'?';};

function render(z){
  Z=z; T=z.t; if(T){ SEL=T.id; try{localStorage.setItem('tonie',SEL)}catch(e){} if(location.hash.slice(1)!==SEL) history.replaceState(null,'','#'+encodeURIComponent(SEL)); }
  const n=z.tonies.length, a=z.tonies.filter(t=>t.aktiv).length;
  $('#sub').textContent=n?`${n} Kreativ-Tonie${n>1?'s':''}, davon ${a} automatisch bespielt.`+(z.cloud_abgerufen?` Stand der Tonie-Cloud: ${zeit(z.cloud_abgerufen)}.`:''):'';
  const ce=$('#cloudErr'); ce.style.display=z.cloud_fehler?'flex':'none';
  if(z.cloud_fehler) ce.textContent=`Die Tonie-Cloud ist nicht erreichbar: ${z.cloud_fehler}`;
  $('#abrufen').disabled=!!z.busy;
  $('#tonies').innerHTML=z.tonies.map(t=>`<button class="tn ${t.id===SEL?'sel':''} ${t.fehlt?'fehlt':''}" data-id="${esc(t.id)}" aria-pressed="${t.id===SEL}">
      ${t.bild?`<img src="${esc(t.bild)}" alt="" onerror="this.outerHTML='<span class=ph>${initial(t.name)}</span>'">`:`<span class="ph" aria-hidden="true">${initial(t.name)}</span>`}
      <span><span class="t1">${esc(t.name)}</span>
      <span class="t2">${t.doppelt?'<span class="warn">Name doppelt</span><br>':''}${z.busy===t.id?'Wird gerade bespielt':t.fehlt?'Nicht mehr im Konto':t.aktiv?(t.pause_bis?'Pausiert':`Täglich um ${t.uhrzeit} Uhr`):'Nicht eingeplant'}<br>
      ${t.inhalt.length?'Drauf: '+esc(t.inhalt[0])+(t.inhalt.length>1?` und ${t.inhalt.length-1} weitere`:''):'Leer'}</span></span></button>`).join('')
    || `<p class="empty">Noch keine Tonies geladen. ${z.cloud_fehler?'':'Klick auf „Tonies abrufen“.'}</p>`;
  document.querySelectorAll('.tn').forEach(b=>b.onclick=()=>{SEL=b.dataset.id; DIRTY=null; tick();});
  renderDetail();
}

function renderDetail(){
  const z=Z, t=T, D=$('#detail');
  if(!t){ D.innerHTML=''; return; }
  const busyHier=z.busy===t.id, frei=t.frei_s, gesamt=(t.belegt_s||0)+(frei||0);
  let h='';
  if(t.pause_bis) h+=`<div class="note"><b>„${esc(t.name)}“ ist pausiert ${t.pause_bis==='immer'?'bis auf Weiteres':'bis einschließlich '+dDE(t.pause_bis)}.</b><button data-pause="">Pause beenden</button></div>`;
  const doppelt=(z.tonies.find(x=>x.id===t.id)||{}).doppelt;
  if(doppelt) h+=`<div class="note err">Mehrere Tonies heißen „${esc(t.name)}“. Benenne sie in der Tonies-App unter Meine Tonies, Kreativ-Tonie, Name unterschiedlich und klick dann auf „Tonies abrufen“. Sonst ist nicht eindeutig, welcher Tonie welchen Ordner bekommt.</div>`;
  if(!t.ordner){
    h+=`<section><h2>Ordner zuordnen</h2>
      <p>Für diesen Tonie ist noch kein Ordner festgelegt. Leg einen Ordner <code>${esc(z.wurzel)}/${esc(t.name)}</code> an
      und füll ihn mit Hörspielen. Er wird dann automatisch zugeordnet. Oder wähle einen vorhandenen Ordner:</p>
      <div class="row"><label for="ordnerNeu" class="muted">Ordner</label><select id="ordnerNeu"><option value="">Ordner wählen</option>${['/',...z.ordner_liste].map(o=>`<option value="${esc(o)}">${esc(ordnerLabel(o))}</option>`).join('')}</select>
      <button class="primary" id="ordnerSet">Zuordnen und einplanen</button></div></section>`;
  } else {
    const nx=t.plan.find(r=>r.termin);
    h+=`<section><h2>Als Nächstes auf „${esc(t.name)}“</h2>
      <p class="next">${nx?esc(nx.name):(t.aktiv?'Keine Folge geplant':'Die Automatik ist aus')}</p>
      <p class="muted">${nx&&t.naechster?`${tagKurz(nx.termin)} um ${t.uhrzeit} Uhr`:(t.plan.length?'':'Noch keine Folgen im Ordner.')}</p>
      <div class="row">${t.aktiv?'':'<button id="anmachen">Automatik einschalten</button>'}
      <button class="primary" id="jetzt" ${z.busy||!t.plan.some(r=>!r.aus&&!r.zu_lang&&!r.defekt)||t.fehlt?'disabled':''}>Jetzt aufspielen</button></div>
      ${t.aktiv?'':'<p class="muted" style="margin:12px 0 0">Solange die Automatik aus ist, bleibt der Tonie, wie er ist. Nur „Jetzt aufspielen“ ändert ihn.</p>'}
      ${t.zuletzt?`<p class="muted" style="margin:12px 0 0">Zuletzt aufgespielt: ${esc(t.zuletzt)} am ${dDE(t.datum)}.</p>`:''}</section>`;
  }
  h+=`<section><h2>Gerade auf „${esc(t.name)}“</h2>
    ${t.inhalt.length?t.inhalt.map((c,i)=>`<div class="chap"><span class="no">${i+1}</span><span>${esc(c.titel)}</span><span class="d">${mmss(c.sek)}</span></div>`).join(''):'<p class="empty">Der Tonie ist leer.</p>'}
    ${gesamt?`<div class="bar" role="img" aria-label="${Math.round((t.belegt_s||0)/60)} von ${Math.round(gesamt/60)} Minuten belegt"><i style="width:${Math.min(100,100*(t.belegt_s||0)/gesamt)}%"></i></div>
      <p class="muted">${Math.round((t.belegt_s||0)/60)} Minuten belegt${frei!=null?`, ${Math.round(frei/60)} Minuten frei`:''}.</p>`:''}
    <p class="muted" style="margin:0">${t.abgerufen?'Stand: '+zeit(t.abgerufen)+'.':''}${busyHier?' '+esc(z.msg):''}</p></section>`;
  if(t.ordner){
    h+=`<section><h2>Plan</h2>
      <div class="row" style="margin-bottom:12px"><button id="mischen">Mischen</button><span class="muted">Ordner: <code>${esc(t.pfad)}</code></span></div>
      <ol id="list">${t.plan.length?t.plan.map((r,i)=>`<li class="f ${r.aus||r.zu_lang||r.defekt?'off':''}" draggable="true" data-n="${esc(r.name)}">
       <div class="date ${r.termin===z.heute?'today':''}">${r.termin?tag(r.termin):(r.aus?'<b>Ausgesetzt</b>':r.zu_lang?'<b>Zu lang</b>':r.defekt?'<b>Defekt</b>':(t.aktiv?'<b>Pause</b>':'<b>Nicht geplant</b>'))}</div>
       <div><div class="nm">${esc(r.name)}</div>
         <div class="muted">${r.podcast?'Podcast, ':''}${r.minuten?r.minuten+' Minuten, ':''}${r.dateien} ${r.dateien===1?'Datei':'Kapitel'}${r.zu_lang?`<br><span class="warn">Länger als ${Math.round(z.max)} Minuten, wird übersprungen.</span>`:''}${r.defekt?'<br><span class="warn">Datei leer oder defekt. Bitte neu kopieren.</span>':''}</div></div>
       <div class="acts"><span class="handle" aria-hidden="true" title="Zum Verschieben ziehen">⠿</span>
         <button data-a="up" ${i===0?'disabled':''} aria-label="„${esc(r.name)}“ nach oben">Hoch</button><button data-a="down" ${i===t.plan.length-1?'disabled':''} aria-label="„${esc(r.name)}“ nach unten">Runter</button>
         <button data-a="next">Als Nächstes</button><button data-a="aus">${r.aus?'Einplanen':'Aussetzen'}</button></div></li>`).join('')
       :`<p class="empty">Noch keine Folgen. Lege MP3-Dateien oder Ordner in <code>${esc(t.pfad)}</code>.</p>`}</ol></section>
    <section><h2>Podcasts für „${esc(t.name)}“</h2>
      <p class="muted">Neue Folgen werden automatisch geladen und beim nächsten Termin vor der geplanten Folge aufgespielt. Danach laufen sie im normalen Plan mit. Schon erschienene Folgen werden nicht geladen.</p>
      ${t.podcasts.map(a=>`<div class="pod" data-abo="${esc(a.id)}"><div><div class="nm">${esc(a.titel)}</div>
        <div class="muted">${a.laeuft?'Wird gerade geprüft':'Zuletzt geprüft: '+zeit(a.geprueft)}${a.zuletzt?`<br>Neueste geladene Folge: ${esc(a.zuletzt)}`:''}${a.fehler?`<br><span class="warn">${esc(a.fehler)}</span>`:''}</div></div>
        <div class="acts"><label class="check"><input type="checkbox" data-pa ${a.aktiv?'checked':''}> Neue Folgen laden</label>
        <button data-pp ${a.laeuft?'disabled':''}>Jetzt prüfen</button></div></div>`).join('')}
      <label for="feed">Feed-Adresse (RSS)</label>
      <div class="feed"><input type="url" id="feed" placeholder="https://beispiel.de/podcast/feed.xml" autocomplete="off"><button id="feedAdd">Abonnieren</button></div>
      <p class="muted" style="margin:8px 0 0">Die Adresse steht meist auf der Webseite des Podcasts unter „RSS“ oder „Abonnieren“.</p></section>
    <section><h2>Einstellungen für „${esc(t.name)}“</h2>
      <div class="form">
        <span class="muted">Automatik</span><label class="check"><input type="checkbox" id="aktiv" ${t.aktiv?'checked':''}> Jeden Abend bespielen</label>
        <label for="uhrzeit">Uhrzeit</label><span><input type="time" id="uhrzeit" value="${esc(t.uhrzeit)}"></span>
        <label for="modus">Nach jeder Runde</label><span><select id="modus"><option value="reihenfolge">Gleiche Reihenfolge</option><option value="zufall">Neu mischen</option></select></span>
        <label for="ordner">Ordner</label><span><select id="ordner">${['/',...z.ordner_liste].map(o=>`<option value="${esc(o)}" ${o===t.ordner?'selected':''}>${esc(ordnerLabel(o))}</option>`).join('')}</select></span>
        <span></span><span><button class="primary" id="save">Speichern</button></span>
        <label for="pauseDate">Pausieren bis</label><span class="row"><input type="date" id="pauseDate"><button id="pauseSet">Pausieren</button>
          <button data-pause="immer">Unbefristet pausieren</button>${t.pause_bis?'<button data-pause="">Pause beenden</button>':''}</span>
      </div></section>`;
  }
  h+=`<section><h2>Zuletzt aufgespielt</h2><div class="hist">${t.verlauf.length?t.verlauf.map(v=>`<div><span>${esc(v.name)}${v.ok?'':`<br><span class="warn">Fehlgeschlagen${v.fehler?': '+esc(v.fehler):''}</span>`}</span><span class="muted">${zeit(v.zeit)}</span></div>`).join(''):'<p class="empty">Noch nichts aufgespielt.</p>'}</div></section>`;
  const fokus=document.activeElement&&document.activeElement.id;
  if(['uhrzeit','modus','ordner','pauseDate','ordnerNeu','feed'].includes(fokus) || DIRTY===t.id) return;   // ungespeicherte Eingaben nicht überschreiben
  D.innerHTML=h;
  if($('#modus')) $('#modus').value=t.modus;
  if($('#feed')){ $('#feed').value=FEED; $('#feed').oninput=e=>FEED=e.target.value; }
  D.oninput=D.onchange=e=>{ if(['uhrzeit','modus','ordner','aktiv','ordnerNeu'].includes(e.target.id)) DIRTY=T.id; };
  bind();
}
const order=()=>T.plan.map(r=>r.name);
function bind(){
  document.querySelectorAll('li.f').forEach(li=>{
    const n=li.dataset.n;
    li.querySelectorAll('button[data-a]').forEach(b=>b.onclick=()=>{
      const a=b.dataset.a, q=order(), i=q.indexOf(n);
      if(a==='up'||a==='down'){ const j=a==='up'?i-1:i+1; [q[i],q[j]]=[q[j],q[i]]; api('/api/reihenfolge',{queue:q}).then(render); }
      if(a==='next') api('/api/naechste',{name:n}).then(render);
      if(a==='aus') api('/api/aussetzen',{name:n}).then(render);
    });
    li.ondragstart=e=>{dragName=n; li.classList.add('drag'); e.dataTransfer.effectAllowed='move';};
    li.ondragend=()=>{dragName=null; li.classList.remove('drag'); document.querySelectorAll('.over').forEach(x=>x.classList.remove('over'));};
    li.ondragover=e=>{e.preventDefault(); li.classList.add('over');};
    li.ondragleave=()=>li.classList.remove('over');
    li.ondrop=e=>{e.preventDefault(); if(!dragName||dragName===n) return; const q=order().filter(x=>x!==dragName); q.splice(q.indexOf(n),0,dragName); dragName=null; api('/api/reihenfolge',{queue:q}).then(render);};
  });
  document.querySelectorAll('[data-pause]').forEach(b=>b.onclick=()=>api('/api/pause',{bis:b.dataset.pause||null}).then(render));
  const on=(id,fn)=>{const e=$('#'+id); if(e) e.onclick=fn;};
  on('jetzt',()=>{ const nx=T.plan.find(r=>!r.aus&&!r.zu_lang&&!r.defekt); if(nx&&confirm(`„${nx.name}“ jetzt auf „${T.name}“ spielen? Was gerade drauf ist, wird ersetzt.`)) api('/api/jetzt',{}).then(render); });
  on('mischen',()=>api('/api/mischen',{}).then(render));
  document.querySelectorAll('.pod').forEach(d=>{ const abo=d.dataset.abo;
    d.querySelector('[data-pp]').onclick=()=>api('/api/podcast/pruefen',{abo}).then(render);
    d.querySelector('[data-pa]').onchange=e=>api('/api/podcast/aktiv',{abo,aktiv:e.target.checked}).then(render); });
  on('feedAdd',async()=>{ const u=$('#feed').value.trim(); if(!u) return alert('Bitte die Feed-Adresse eintragen.');
    const b=$('#feedAdd'); b.disabled=true; b.textContent='Wird geprüft …';
    try{ const z=await api('/api/podcast/neu',{url:u}); FEED=''; render(z); }catch(e){ b.disabled=false; b.textContent='Abonnieren'; } });
  on('anmachen',()=>{ if(confirm(`„${T.name}“ ab jetzt jeden Abend um ${T.uhrzeit} Uhr automatisch neu bespielen? Was gerade drauf ist, wird dabei ersetzt.`)) api('/api/einstellungen',{aktiv:true}).then(render); });
  on('pauseSet',()=>{ const d=$('#pauseDate').value; if(!d) return alert('Bitte ein Datum wählen.'); api('/api/pause',{bis:d}).then(render); });
  on('save',()=>{ const o=$('#ordner').value;
    if(o!==T.ordner && !confirm('Ordner wechseln? Der Plan dieses Tonies beginnt dann neu.')) return;
    DIRTY=null; api('/api/einstellungen',{uhrzeit:$('#uhrzeit').value,modus:$('#modus').value,ordner:o,aktiv:$('#aktiv').checked}).then(render); });
  on('ordnerSet',()=>{ const o=$('#ordnerNeu').value; if(!o) return alert('Bitte einen Ordner wählen.'); DIRTY=null; api('/api/einstellungen',{ordner:o,aktiv:true}).then(render); });
}
$('#abrufen').onclick=async()=>{ const b=$('#abrufen'); b.disabled=true; b.textContent='Wird abgerufen …'; try{ render(await api('/api/tonies',{})); }catch(e){} b.disabled=false; b.textContent='Tonies abrufen'; };
async function tick(){ try{ const r=await fetch('/api/zustand'+(SEL?'?t='+encodeURIComponent(SEL):'')); render(await r.json()); }catch(e){} }
window.onhashchange=()=>{ SEL=decodeURIComponent(location.hash.slice(1))||SEL; tick(); };
tick(); setInterval(()=>{ if(!dragName) tick(); }, 8000);
</script></body></html>"""


def zeige_liste():
    z = zustand()
    for t in z["tonies"]:
        d = zustand(t["id"])["t"]
        print(f"\n■ {d['name']} · Ordner: {d['ordner'] or '–'} · {'täglich ' + d['uhrzeit'] if d['aktiv'] else 'nicht eingeplant'}"
              f" · Pause: {d['pause_bis'] or '–'}")
        print("  Drauf: " + (", ".join(c["titel"] for c in d["inhalt"]) or "leer"))
        for r in d["plan"]:
            when = r["termin"] or ("ausgesetzt" if r["aus"] else "zu lang" if r["zu_lang"] else "DEFEKT" if r["defekt"] else "–")
            print(f"  {when:>10}  {r['name']}  ({r['dateien']} Datei(en), {r['minuten']} min)")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--jetzt":
        cloud_abrufen()
        s = laden()
        wunsch = " ".join(sys.argv[2:]).strip().casefold()
        ids = [i for i, t in s["tonies"].items() if (t["name"].casefold() == wunsch) if wunsch] or \
              [i for i, t in s["tonies"].items() if t["aktiv"]]
        if len(ids) != 1:
            sys.exit("Bitte den Namen des Tonies angeben: " + ", ".join(t["name"] for t in s["tonies"].values()))
        aufspielen(ids[0], force=True)
    elif arg == "--liste":
        try:
            cloud_abrufen()
        except Exception as e:  # noqa
            print(f"(Tonie-Cloud nicht erreichbar: {e})")
        zeige_liste()
    elif arg == "--version":
        print(VERSION)
    elif arg == "--tonies":
        for t in api().get_all_creative_tonies():
            print(f" • {feld(t, 'name')}")
    else:
        log(f"Tonie Management {VERSION}")
        threading.Thread(target=planer, daemon=True).start()
        threading.Thread(target=podcast_waechter, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", PORT), Web).serve_forever()
