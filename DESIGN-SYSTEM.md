# Design-System

Gilt für die Weboberfläche in `app/tonie_management.py` (Konstante `HTML`). Grundlage sind die 20 Regeln gegen KI-Look.

## Farben

| Rolle | Dunkel (Standard) | Hell | Einsatz |
|---|---|---|---|
| Hintergrund | `#121417` | `#ffffff` | Seite |
| Text | `#eef0f4` | `#14182b` | Fließtext, Überschriften |
| Gedämpft | `#a7adba` | `#4f5566` | Nebeninfos, Zeitangaben |
| Linie | `#2c3038` | `#dde0e6` | Trennlinien, Rahmen |
| Akzent | `#c2352b` | `#b8342a` | Haupt-Button, Markierung |
| Erfolg | `#4fd1c5` | `#0b6e69` | „erledigt“ |
| Warnung | `#ff8a80` | `#b42318` | Fehler, Ablauf |
| Fokus | `#8aa2ff` | `#1e3fd6` | Tastatur-Fokus |

Kontrast Text zu Hintergrund mindestens 4,5:1. Ein Grundton, höchstens zwei Akzente. Keine Creme- oder Beige-Töne.

## Schrift

- Systemschrift: `ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif`. Nichts von Google Fonts oder anderen Servern laden.
- Fließtext 16 px, Zeilenhöhe 1,5. Nichts unter 16 px außer Code.
- Überschriften: H1 28 px, H2 18 px, normal geschrieben, keine Großbuchstaben-Zeilen darüber.

## Abstände und Raster

- Seite höchstens 820 bis 980 px breit, Rand 20 px (Handy 16 px)
- Abschnitte durch eine Linie oben und 24 px Abstand trennen, nicht durch Karten
- Listen als Zeilen mit Trennlinie

## Bausteine

| Baustein | Regel |
|---|---|
| Button | mindestens 44 px hoch, Text statt Symbol, Radius 8 px. Haupt-Button in Akzentfarbe, sonst Rahmen |
| Formularfeld | mindestens 44 px hoch, immer mit `<label>`, sichtbarer Fokus |
| Hinweis | Rahmen in Warn- oder Hinweisfarbe, ganzer Satz, kein farbiger Rand links |
| Status | als Wort („Läuft“, „Fehler“), keine pulsierenden Punkte |
| Reiter | unterstrichen, auf dem Handy seitlich wischbar |

## Bedienung (UX-Gesetze)

| Gesetz | Regel für dieses Projekt |
|---|---|
| Hick | Pro Ansicht eine Hauptaktion, seltene Optionen nach hinten |
| Fitts | Wichtige Ziele groß und nah, Hauptaktion auf dem Handy im Daumenbereich |
| Jakob | Navigation, Formulare und Suche dort, wo man sie von anderen Seiten kennt |
| Miller | Höchstens 5 bis 7 Dinge auf einmal, lange Listen gruppieren |
| Doherty | Reaktion unter 400 ms, sonst sofort als Text zeigen, dass etwas läuft |
| Nähe | Zusammengehöriges dicht beieinander, Abstand trennt |
| Ähnlichkeit | Gleiches sieht gleich aus, etwa alle Löschen-Buttons |
| Gemeinsame Region | Gruppen durch Linie oder Fläche, sparsam |
| Visuelle Hierarchie | Pro Ansicht ist eine Sache klar die wichtigste |
| Schrittweise Offenlegung | Erweiterte Einstellungen einklappen |
| Wiedererkennen statt Erinnern | Auswahl statt Freitext, Beispiele in Feldern |
| Von Restorff | Nur das Wichtigste fällt auf, ein Akzent |
| Höhepunkt und Ende | Klare Bestätigung nach dem Speichern oder Abschließen |
| Ziel-Gradient | Fortschritt zeigen, etwa „67 von 82 verarbeitet“ |
| Serielle Position | Das Wichtigste an den Anfang oder ans Ende einer Liste |
| Tesler | Gute Voreinstellungen statt Pflichtfelder |
| Postel | Tolerant bei Eingaben, einheitlich bei Ausgaben |
| Ästhetik und Nutzbarkeit | Gutes Aussehen ersetzt keinen Test: jede Funktion durchklicken |

## Nicht verwenden

Pfeile auf Buttons, `·` zwischen Wörtern, Eyebrows, Emojis und Deko-Icons, Glows und Verläufe, Pills über Überschriften, nummerierte Abschnitte ohne echte Reihenfolge, Einblend-Effekte beim Scrollen, erfundene Zahlen, Zwei-Wort-Sätze.

## Vor der Abgabe

1. Auf 390 px und 1280 px Breite ansehen
2. Alle Klickflächen und Schriftgrößen messen
3. Mit Tastatur bedienen: jeder Fokus sichtbar
4. Die UX-Gesetze oben durchgehen und Verstöße beheben
