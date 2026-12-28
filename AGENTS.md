# AGENTS.md

Anweisungen für KI-Agenten (Claude, Codex und andere), die in diesem Repository arbeiten. Menschen lesen die README.

## Projekt in einem Satz

Tonie Management spielt jeden Abend automatisch die nächste Hörspielfolge aus einem Ordner auf die Kreativ-Tonies der Kinder, mit eigenem Plan, eigener Uhrzeit und Verlauf pro Tonie.

## Vor jeder Änderung lesen

- `ARCHITECTURE.md`: Aufbau, Datenfluss, wo was liegt
- `DESIGN-SYSTEM.md`: Farben, Schrift, Bausteine der Weboberfläche
- `SECURITY.md`: was nie passieren darf

## Arbeitsweise

1. Erst verstehen, dann ändern: betroffene Stellen in `app/tonie_management.py` lesen, nicht raten.
2. Kleine, nachvollziehbare Schritte. Keine Umbauten nebenbei.
3. Jede Änderung mit Test. Ein behobener Fehler bekommt einen Test, der ihn vorher gezeigt hätte.
4. Vor der Abgabe ausführen: `python tests/test_web.py`
5. Nichts behaupten, was nicht geprüft ist. Was die Tonie-Cloud braucht, lässt sich hier nur mit echten Zugangsdaten prüfen: das klar sagen.

## Regeln für Code

- **Lesbarkeit:** Namen sagen, was, nicht wie. Eine Aufgabe pro Funktion. Kommentare erklären das Warum. Jemand Neues muss den Code ohne Nachfrage verstehen.
- **Abhängigkeiten:** Standardbibliothek plus `tonie-api` und `mutagen` (siehe `requirements.txt`). Neue Pakete nur mit Begründung.
- **Sprache:** Oberfläche, Meldungen und Kommentare auf Deutsch.
- **Eine Datei:** Dienst und Weboberfläche liegen bewusst zusammen in `app/tonie_management.py`.

## Sicherheit (Kurzfassung, Details in SECURITY.md)

- tonies-Zugangsdaten nur aus `.env`, nie in Code, Logs, Fehlermeldungen oder Antworten.
- Änderungen nur per JSON von der eigenen Adresse annehmen (`fremd()`), Anfragen höchstens 64 KB.
- Jede Eingabe prüfen: Uhrzeit, Datum, Ordner nur aus der vorhandenen Liste.
- Alle Namen und Titel in der Oberfläche durch `esc()`.
- Nichts aufspielen, solange die Automatik eines Tonies aus ist, außer über „Jetzt aufspielen“.

## Weboberfläche

Gestaltung nur nach `DESIGN-SYSTEM.md`. Vor der Abgabe auf Handybreite (390 px) und Desktop ansehen.

## Version veröffentlichen

1. `VERSION` in `app/tonie_management.py` und `CHANGELOG.md` erhöhen (Fehler = Patch, Neues = Minor, Bruch = Major)
2. Nach `main` pushen, Tests müssen grün sein
3. Release mit Tag `vX.Y.Z` anlegen. GitHub baut `ghcr.io/bestbirchwood/tonie-management:X` für amd64 und arm64

## Nicht tun

- `data/` oder `.env` anfassen oder einchecken
- Force-Pushes auf `main`
- Inhalte eines Tonies ersetzen, ohne dass der Nutzer es eingeschaltet oder bestätigt hat
