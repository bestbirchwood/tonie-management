# Architektur

Wie Tonie Management aufgebaut ist. Kurz halten und bei jeder größeren Änderung mitpflegen.

## Überblick

Der Dienst liest die Kreativ-Tonies aus dem tonies-Konto, ordnet jedem einen Unterordner im Hörspiel-Ordner zu und plant daraus Folge für Folge. Zur eingestellten Uhrzeit ersetzt er den Inhalt des Tonies durch die nächste Folge. Abonnierte Podcasts werden alle 3 Stunden gefragt; neue Folgen landen in `data/podcasts/` und rücken im Plan nach vorne.

```
Hörspiel-Ordner (NAS, nur lesend)          tonies-Konto (tonie-api)
        │  Folgen je Unterordner                  ▲   │
        ▼                                         │   │ Tonies, Inhalt
app/tonie_management.py ──────────────────────────┘   │
   │  Plan, Zeitplan, Upload                ◄─────────┘
   ├──► data/stand.json (Pläne, Verlauf, Einstellungen)
   ├──► data/dauer.json (Laufzeiten der Dateien)
   ├──► data/podcasts/<Abo>/ (geladene Podcast-Folgen)  ◄── app/podcasts.py ◄── Podcast-Feeds (RSS)
   └──► Weboberfläche, Port 8095
```

## Bausteine

| Teil | Funktion | Aufgabe |
|---|---|---|
| Ordner | `unterordner()`, `folgen()`, `ordnername()` | Folgen je Tonie finden, Kapitel zusammenfassen |
| Laufzeit | `dauer()` | Länge mit mutagen messen, im Cache merken, über 89 Minuten überspringen |
| Plan | `plan()`, `abgleichen()`, `naechster_termin()`, `pausiert_am()` | Reihenfolge, Aussetzen, Pausen, nächster Termin |
| Cloud | `api()`, `cloud_abrufen()`, `tonie_info()` | Tonies und ihren Inhalt laden |
| Aufspielen | `aufspielen()` | Inhalt ersetzen, Ergebnis in den Verlauf |
| Zeitplan | `planer()` | alle 30 Sekunden prüfen, welcher Tonie dran ist |
| Podcast-Abos | `abo_anlegen()`, `podcast_pruefen()`, `neue_folgen_laden()`, `podcast_waechter()`, `podcast_folgen()` | Abos verwalten, neue Folgen laden und im Plan nach vorne holen |
| Feeds | `app/podcasts.py`: `pruefe_adresse()`, `feed_laden()`, `feed_lesen()`, `herunterladen()`, `dateiname()` | Netzwerk und Dateien, ohne Wissen über Tonies |
| Weboberfläche | `Web`, `zustand()`, `aendern()`, `HTML` | Anzeige und Änderungen |
| Tests | `tests/test_web.py`, `tests/test_podcasts.py` | Seite, Sicherheits-Header, Schutz gegen fremde Anfragen; Feed lesen, Adressen prüfen, Laden und Vorziehen |

## Daten

- **Gespeichert:** Zuordnung Tonie ↔ Ordner, Pläne, Uhrzeiten, Pausen, Verlauf, Laufzeiten, Podcast-Abos (Feed-Adresse und Kennungen bekannter Folgen) und die geladenen Podcast-Folgen.
- **Nicht gespeichert:** Audiodateien (bleiben im Hörspiel-Ordner), das tonies-Passwort außerhalb von `.env`.
- **Sicherung:** `data/` mit der normalen Sicherung, `.env` bleibt auf dem Gerät.

## Schnittstellen nach außen

| Ziel | Wozu | Zugang |
|---|---|---|
| tonies-Cloud (inoffiziell, über `tonie-api`) | Tonies lesen, Inhalt hochladen | E-Mail und Passwort aus `.env` |
| Podcast-Feeds und ihre Audiodateien | neue Folgen finden und laden | ohne, nur öffentliche Adressen |

## Betrieb

- **Abbild:** `ghcr.io/bestbirchwood/tonie-management:1`, amd64 und arm64
- **Start / Update:** `bash install.sh`, danach `docker compose pull && docker compose up -d`
- **Port:** im Container immer 8095, außen `PORT` aus `.env`
- **Protokoll:** `docker logs -f tonie-management`

## Entscheidungen

| Datum | Entscheidung | Warum |
|---|---|---|
| 2026-11 | Ein Ordner pro Tonie, automatisch nach Namen zugeordnet | kein Konfigurieren nötig, Ordner im Finder sichtbar |
| 2026-11 | Automatik bleibt aus, bis man sie einschaltet | ein neuer Tonie soll nie ungefragt überschrieben werden |
| 2026-11 | Folgen über 89 Minuten werden übersprungen | ein Kreativ-Tonie fasst etwa 90 Minuten |
| 2026-12 | Fertiges Abbild von GitHub statt lokal bauen | Updates nachts über `docker compose pull` |
| 2026-12 | Änderungen nur per JSON von der eigenen Adresse | Schutz gegen fremde Webseiten im selben Browser |
| 2026-12 | Podcast-Folgen in `data/podcasts/` statt im Hörspiel-Ordner | der Hörspiel-Ordner bleibt nur lesbar eingebunden, die Compose-Datei muss sich nicht ändern |
| 2026-12 | Neue Podcast-Folgen vorne in den Plan, beim Abonnieren keine alten | die neue Folge kommt am nächsten Abend, ohne einen Stapel alter Folgen |
