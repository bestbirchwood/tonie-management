# Sicherheit

## Lücke melden

Bitte keine öffentlichen Issues für Sicherheitsprobleme. Melde sie über „Report a vulnerability“ im Reiter **Security** dieses Repositorys.

## Unterstützte Versionen

| Version | Sicherheitsupdates |
|---|---|
| 1.x | ja |
| älter | nein |

## Für den Betrieb

- Die Weboberfläche hat **keine Anmeldung**. Betreibe sie nur im Heimnetz und richte **keine Portfreigabe** im Router ein. Für unterwegs ein VPN nutzen.
- E-Mail und Passwort deines tonies-Kontos stehen nur in `.env` (Rechte 600). Diese Datei nie teilen oder einchecken.
- Der Dienst nutzt eine inoffizielle Schnittstelle der tonies-Cloud. Sie kann sich jederzeit ändern.

## Was das Projekt absichert

- Änderungen nur per JSON von der eigenen Adresse, Anfragen höchstens 64 KB
- Sicherheits-Header: Content-Security-Policy, X-Frame-Options, nosniff, Referrer-Policy
- Uhrzeit, Datum und Ordner werden auf dem Server geprüft, Ordner nur aus der vorhandenen Liste
- Alle Namen und Titel werden beim Anzeigen escaped
- Der Hörspiel-Ordner ist im Container nur lesbar eingebunden
- Zugangsdaten tauchen nicht in Antworten oder Fehlermeldungen auf

## Bekannte Grenzen

- Kein HTTPS im Heimnetz
- Dependabot meldet Lücken und schlägt wöchentlich Updates vor. `tonie-api` ist eine inoffizielle Bibliothek und wird selten aktualisiert.
