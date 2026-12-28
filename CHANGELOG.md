# Änderungen

## 1.2.0 – 2026-12-28
Podcasts abonnieren.

- Je Tonie Podcasts per Feed-Adresse (RSS) abonnieren, zum Beispiel das Lachlabor des BR
- Neue Folgen werden alle 3 Stunden gesucht, automatisch geladen und beim nächsten Termin vor der geplanten Folge aufgespielt. Danach laufen sie im normalen Plan mit
- Beim Abonnieren werden nur neue Folgen geladen, keine alten. Beiträge unter 5 Minuten (meist Ankündigungen) und über 89 Minuten werden übersprungen
- Podcast-Folgen liegen in `data/podcasts/` und sind im Plan als „Podcast“ markiert. Abos lassen sich anhalten, geladene Folgen bleiben
- Feeds dürfen nur auf öffentliche Adressen zeigen, auch bei Weiterleitungen. Größengrenzen für Feed und Folge
- Fehler behoben: Audiodateien ohne Tags (zum Beispiel MP3 ohne ID3) galten als defekt und wurden übersprungen

## 1.1.1 – 2026-12-21
Neues Aussehen der Weboberfläche, Funktionen unverändert.

- Weißer Hintergrund statt Creme, Abschnitte durch Linien statt Karten getrennt, dunkler Modus neutral
- Schrift mindestens 16 px, alle Buttons und Felder mindestens 44 px hoch
- Buttons mit Text statt Symbolen: Hoch, Runter, Als Nächstes, Aussetzen. Auf dem Handy als 2×2-Raster
- Alle Felder in den Einstellungen haben Beschriftungen, sichtbarer Tastatur-Fokus
- Keine Emojis mehr, Tonies ohne Bild zeigen ihren Anfangsbuchstaben
- Hinweise als ganze Sätze statt mit Punkten getrennt

## 1.1.0 – 2026-12-17
Updates kommen jetzt fertig von GitHub.

- Fertiges Docker-Abbild `ghcr.io/bestbirchwood/tonie-management` für Raspberry Pi (arm64) und PC (amd64), gebaut von GitHub Actions
- `docker-compose.yml` nutzt das Abbild `:1`, Aktualisieren mit `docker compose pull && docker compose up -d`
- `install.sh` funktioniert auch ohne geklontes Repo und lädt das Abbild statt es zu bauen
- Weboberfläche nimmt Änderungen nur noch von sich selbst an (Schutz gegen fremde Webseiten), dazu Sicherheits-Header und eine Größengrenze für Anfragen
- Ein in `.env` geänderter `PORT` funktioniert jetzt (vorher lauschte der Dienst im Container auf dem falschen Port)
- Docker prüft regelmäßig, ob die Weboberfläche antwortet
- `--version` zeigt die Version, Tests laufen bei jedem Push

## 1.0.0 – 2026-11-13
Erste öffentliche Version.

- Mehrere Kreativ-Tonies mit eigenem Ordner, eigener Uhrzeit, eigenem Plan und Verlauf
- Anzeige, was gerade auf jedem Tonie liegt (Kapitel, belegte/freie Minuten)
- Plan per Ziehen oder ↑↓ umsortieren, Folgen aussetzen, „als Nächstes“, mischen
- Pause bis Datum oder unbefristet, „Jetzt aufspielen“
- Überspringt Folgen über 89 Minuten sowie leere/defekte Dateien
- Automatische Ordnerzuordnung nach Tonie-Namen; Automatik bleibt aus, bis sie eingeschaltet wird
- Einrichtung per `install.sh`, Betrieb als Docker-Container
