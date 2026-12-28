# Tonie Management – Podcast-Abos. Geschrieben von Claude (KI-Assistent von Anthropic). Lizenz: MIT.
"""Podcast-Feeds lesen und einzelne Folgen herunterladen.

Nur Netzwerk und Dateien, kein Wissen über Tonies oder Pläne: das erledigt tonie_management.py.
Alles, was aus einem Feed kommt (Titel, Adressen, Längen), ist fremder Inhalt und wird geprüft,
bevor es benutzt wird.
"""
import email.utils
import hashlib
import ipaddress
import os
import re
import socket
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse

FEED_MAX = 5 * 1024 * 1024           # ein Feed mit vielen hundert Folgen ist selten größer als 2 MB
DATEI_MAX = 300 * 1024 * 1024        # eine Kinderfolge von 90 Minuten hat höchstens etwa 130 MB
ZEITLIMIT = 30
AGENT = "TonieManagement-Podcast/1.0 (+https://github.com/bestbirchwood/tonie-management)"
ENDUNGEN = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
            "audio/aac": ".aac", "audio/ogg": ".ogg", "audio/opus": ".opus"}
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


class FeedFehler(Exception):
    """Meldung, die so in der Weboberfläche angezeigt werden kann."""


def pruefe_adresse(url):
    """Nur http(s) zu öffentlichen Adressen erlauben, damit ein Feed nicht ins Heimnetz greifen kann."""
    u = urlparse(url or "")
    if u.scheme not in ("http", "https") or not u.hostname:
        raise FeedFehler("Die Adresse muss mit https:// oder http:// beginnen.")
    if u.username or u.password:
        raise FeedFehler("Adressen mit Benutzername oder Passwort werden nicht unterstützt.")
    port = u.port or (443 if u.scheme == "https" else 80)
    if port not in (80, 443):
        raise FeedFehler("Nur die üblichen Ports 80 und 443 sind erlaubt.")
    try:
        adressen = {a[4][0] for a in socket.getaddrinfo(u.hostname, port, proto=socket.IPPROTO_TCP)}
    except OSError:
        raise FeedFehler(f"Der Server „{u.hostname}“ wurde nicht gefunden.")
    for a in adressen:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise FeedFehler("Adressen im eigenen Netz sind nicht erlaubt.")
    return url


class _Weiterleitung(urllib.request.HTTPRedirectHandler):
    """Jede Weiterleitung wird genauso geprüft wie die erste Adresse."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        pruefe_adresse(urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_oeffner = urllib.request.build_opener(_Weiterleitung)


def _oeffnen(url):
    pruefe_adresse(url)
    try:
        return _oeffner.open(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=ZEITLIMIT)
    except urllib.error.HTTPError as e:
        raise FeedFehler(f"Der Server antwortet mit Fehler {e.code}.")
    except (urllib.error.URLError, OSError) as e:
        raise FeedFehler(f"Keine Verbindung: {getattr(e, 'reason', e)}")


def feed_laden(url):
    with _oeffnen(url) as r:
        daten = r.read(FEED_MAX + 1)
    if len(daten) > FEED_MAX:
        raise FeedFehler("Der Feed ist größer als 5 MB.")
    return daten


def _sekunden(text):
    """itunes:duration kann „1500“, „25:00“ oder „0:25:00“ sein."""
    teile = (text or "").strip().split(":")
    try:
        werte = [float(t) for t in teile]
    except ValueError:
        return None
    if not 1 <= len(werte) <= 3:
        return None
    sek = 0.0
    for w in werte:
        sek = sek * 60 + w
    return sek


def _datum(text):
    try:
        return email.utils.parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return None


def feed_lesen(daten):
    """RSS-Feed -> (Titel des Podcasts, Folgen von alt nach neu).

    Jede Folge: guid, titel, datum (JJJJ-MM-TT oder None), url, typ, sek (oder None)."""
    if b"<!ENTITY" in daten[:20000]:
        raise FeedFehler("Der Feed enthält Entity-Definitionen und wird aus Sicherheitsgründen nicht gelesen.")
    try:
        wurzel = ET.fromstring(daten)
    except ET.ParseError:
        raise FeedFehler("Unter dieser Adresse liegt kein lesbarer Podcast-Feed (RSS).")
    kanal = wurzel.find("channel")
    if kanal is None:
        raise FeedFehler("Unter dieser Adresse liegt kein Podcast-Feed (RSS).")
    titel = (kanal.findtext("title") or "Podcast").strip()[:200]
    folgen = []
    for item in kanal.findall("item"):
        anhang = item.find("enclosure")
        url = (anhang.get("url") or "").strip() if anhang is not None else ""
        if not url:
            continue                                     # Textbeiträge ohne Audiodatei
        folgen.append({
            "guid": ((item.findtext("guid") or "").strip() or url)[:500],
            "titel": (item.findtext("title") or "Folge").strip()[:200],
            "datum": _datum(item.findtext("pubDate")),
            "url": url,
            "typ": (anhang.get("type") or "").split(";")[0].strip().lower(),
            "sek": _sekunden(item.findtext(ITUNES + "duration")),
        })
    folgen.sort(key=lambda f: f["datum"] or "")          # stabil: gleiche Tage behalten die Feed-Reihenfolge
    return titel, folgen


def kurzname(titel):
    """„Lachlabor - Lustiges Wissen für Kinder“ -> „Lachlabor“."""
    kurz = re.split(r"\s+[-–|:]\s+", titel, maxsplit=1)[0].strip()
    return kurz or titel


def sauber(text, laenge):
    """Text als Dateiname: keine Pfadzeichen, keine Steuerzeichen, kein Punkt am Anfang."""
    text = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lstrip(".")
    return text[:laenge].rstrip() or "Folge"


def endung(folge):
    if folge["typ"] in ENDUNGEN:
        return ENDUNGEN[folge["typ"]]
    ext = os.path.splitext(urlparse(folge["url"]).path)[1].lower()
    return ext if ext in set(ENDUNGEN.values()) else ".mp3"


def dateiname(podcast, folge):
    """Eindeutiger, lesbarer Name: „Lachlabor 2026-12-27 Kann man Wolken wegpusten“ + Endung."""
    teile = [kurzname(podcast)] + ([folge["datum"]] if folge["datum"] else []) + [folge["titel"]]
    return sauber(" ".join(teile), 120) + endung(folge)


def herunterladen(folge, ziel):
    """Lädt die Audiodatei nach `ziel` (erst in eine versteckte Teildatei, dann umbenennen)."""
    teil = os.path.join(os.path.dirname(ziel), "." + hashlib.sha1(ziel.encode()).hexdigest()[:12] + ".teil")
    try:
        with _oeffnen(folge["url"]) as r:
            art = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if art.startswith(("text/", "application/json", "application/xml")):
                raise FeedFehler("Hinter der Folge liegt keine Audiodatei.")
            groesse = 0
            with open(teil, "wb") as f:
                while True:
                    block = r.read(1024 * 256)
                    if not block:
                        break
                    groesse += len(block)
                    if groesse > DATEI_MAX:
                        raise FeedFehler("Die Folge ist größer als 300 MB.")
                    f.write(block)
        os.replace(teil, ziel)
    finally:
        if os.path.exists(teil):
            os.remove(teil)
    return ziel
