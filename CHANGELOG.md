# Änderungen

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
