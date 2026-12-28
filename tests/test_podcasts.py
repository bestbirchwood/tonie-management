"""Podcast-Abos ohne Netz und ohne Tonie-Cloud: Feed lesen, Adressen prüfen, neue Folgen laden und vorziehen."""
import json
import os
import sys
import tempfile
import wave

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "hoerspiele", "Kasper"))
os.environ.update(HOERSPIEL_DIR=os.path.join(tmp, "hoerspiele"), STATE_FILE=os.path.join(tmp, "data", "stand.json"),
                  TONIES_USER="test@example.invalid", TONIES_PASS="x", PODCAST_MIN_MINUTEN="0.01")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import podcasts  # noqa: E402
import tonie_management as tm  # noqa: E402

ok = 0


def check(name, cond):
    global ok
    if not cond:
        sys.exit(f"✗ {name}")
    ok += 1
    print(f"✓ {name}")


def fehler(fn, *a):
    try:
        fn(*a)
    except Exception as e:  # noqa
        return str(e)
    return ""


def wav(pfad, sekunden=2):
    with wave.open(pfad, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000 * sekunden)


def item(guid, titel, datum, dauer="25:00", url=None):
    return (f"<item><title>{titel}</title><guid>{guid}</guid><pubDate>{datum}</pubDate>"
            f"<enclosure url=\"{url or 'https://cdn.example.org/' + guid + '.mp3'}\" type=\"audio/mpeg\" length=\"1\"/>"
            f"<itunes:duration>{dauer}</itunes:duration></item>")


def feed(*items):
    return ("<?xml version='1.0' encoding='UTF-8'?><rss version='2.0' xmlns:itunes='http://www.itunes.com/dtds/podcast-1.0.dtd'>"
            "<channel><title>Lachlabor - Lustiges Wissen für Kinder</title>" + "".join(items) +
            "<item><title>Nur Text</title><guid>t</guid></item></channel></rss>").encode("utf-8")


# ---- Feed lesen
alt = [item("a1", "Kann man Wolken wegpusten?", "Sat, 13 Dec 2026 06:00:00 +0100"),
       item("a2", "Schnarchen Dinos?", "Sat, 20 Dec 2026 06:00:00 +0100", "1500")]
titel, fl = podcasts.feed_lesen(feed(*reversed(alt)))
check("Feed: Titel und Folgen gelesen, Textbeiträge ohne Audio fehlen", titel.startswith("Lachlabor") and len(fl) == 2)
check("Feed: von alt nach neu sortiert", [f["guid"] for f in fl] == ["a1", "a2"])
check("Feed: Länge aus MM:SS und Sekunden", fl[0]["sek"] == 1500 and fl[1]["sek"] == 1500)
check("Feed mit Entity-Definition abgelehnt", "Entity" in fehler(podcasts.feed_lesen, b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>"))
check("Kein Feed: verständliche Meldung", "Podcast-Feed" in fehler(podcasts.feed_lesen, b"<html><body>Hallo</body></html>"))

# ---- Adressen
for url, grund in [("http://127.0.0.1/feed.xml", "lokal"), ("http://localhost/feed.xml", "localhost"),
                   ("https://192.168.178.47/feed.xml", "Heimnetz"), ("file:///etc/passwd", "file"),
                   ("https://feeds.example.org:8080/feed.xml", "Port"), ("https://u:p@feeds.example.org/", "Zugangsdaten")]:
    check(f"Adresse abgelehnt ({grund})", fehler(podcasts.pruefe_adresse, url) != "")

# ---- Dateinamen
f = {"titel": "../../etc/Böse:Folge?", "datum": "2026-12-27", "typ": "audio/mpeg", "url": "https://x.org/a"}
n = podcasts.dateiname("Lachlabor - Lustiges Wissen", f)
check("Dateiname ohne Pfadzeichen", "/" not in n and ":" not in n and not n.startswith(".") and n.endswith(".mp3"))
check("Dateiname beginnt mit Kurzname und Datum", n.startswith("Lachlabor 2026-12-27"))

wav(os.path.join(tmp, "ohne-tags.wav"))
check("Datei ohne Tags hat eine Länge (galt früher als defekt)", tm.dauer(os.path.join(tmp, "ohne-tags.wav")) > 1)

# ---- Abo anlegen und neue Folgen laden (Netz ersetzt)
FEED = {"daten": feed(*alt)}
podcasts.feed_laden = lambda url: FEED["daten"]
tm.podcasts.feed_laden = podcasts.feed_laden
geladen = []


def falsch_laden(folge, ziel):
    geladen.append(folge["guid"])
    wav(ziel)
    return ziel


tm.podcasts.herunterladen = falsch_laden
for nm in ("Folge 1", "Folge 2"):
    wav(os.path.join(tmp, "hoerspiele", "Kasper", nm + ".wav"))
s = tm.laden()
s["tonies"]["t1"] = dict(tm.TONIE, name="Kasper", ordner="Kasper", aktiv=True)
s["tonies"]["t2"] = dict(tm.TONIE, name="Ohne Ordner")
tm.speichern(s)
check("Abo ohne Ordner abgelehnt", "Ordner" in fehler(tm.abo_anlegen, "t2", "https://feeds.example.org/feed.xml"))
tm.abo_anlegen("t1", "https://feeds.example.org/feed.xml")
s = tm.laden()
aid = next(iter(s["podcasts"]))
check("Abo angelegt, alte Folgen nur als bekannt markiert", len(s["podcasts"][aid]["bekannt"]) == 2 and not geladen)
check("Gleiches Abo nicht doppelt", "schon" in fehler(tm.abo_anlegen, "t1", "https://feeds.example.org/feed.xml"))

FEED["daten"] = feed(*alt, item("n1", "Ankündigung", "Sun, 21 Dec 2026 06:00:00 +0100", "3:00:00"),
                     item("n2", "Wächst man im Sommer schneller?", "Sat, 27 Dec 2026 06:00:00 +0100"))
tm.podcast_pruefen(aid)
s = tm.laden()
t = s["tonies"]["t1"]
check("Nur die neue, passende Folge geladen", geladen == ["n2"])
check("Zu lange Folge übersprungen und gemerkt", len(s["podcasts"][aid]["bekannt"]) == 4)
check("Neue Folge steht vorne im Plan", t["queue"][0].startswith("Lachlabor 2026-12-27") and t["queue"][1:] == ["Folge 1", "Folge 2"])
tm.podcast_pruefen(aid)
check("Zweite Prüfung lädt nichts doppelt", geladen == ["n2"])

z = tm.zustand("t1")["t"]
check("Weboberfläche zeigt Abo und kennzeichnet Podcast-Folgen",
      z["podcasts"][0]["titel"].startswith("Lachlabor") and z["plan"][0]["podcast"] and not z["plan"][1]["podcast"])
tm.abo_aendern(aid, False)
check("Abo lässt sich anhalten", tm.laden()["podcasts"][aid]["aktiv"] is False)
check("Ungültiger Wert beim Anhalten abgelehnt", fehler(tm.abo_aendern, aid, "nein"))
check("Stand bleibt gültiges JSON", isinstance(json.load(open(tm.STATE, encoding="utf-8")), dict))
print(f"{ok} Prüfungen bestanden")
