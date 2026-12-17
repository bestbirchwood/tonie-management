"""Schnelltest der Weboberfläche ohne Tonie-Cloud: Seite, Sicherheits-Header, Schutz gegen fremde Anfragen."""
import http.client
import json
import os
import sys
import tempfile
import threading

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "hoerspiele"))
os.environ.update(HOERSPIEL_DIR=os.path.join(tmp, "hoerspiele"), STATE_FILE=os.path.join(tmp, "data", "stand.json"),
                  TONIES_USER="test@example.invalid", TONIES_PASS="x")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import tonie_management as tm  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

srv = ThreadingHTTPServer(("127.0.0.1", 0), tm.Web)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = 0


def req(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def check(name, cond):
    global ok
    if not cond:
        sys.exit(f"✗ {name}")
    ok += 1
    print(f"✓ {name}")


s, h, b = req("GET", "/")
check("Startseite lädt", s == 200 and b"Tonie Management" in b)
check("Sicherheits-Header gesetzt", h.get("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in h.get("Content-Security-Policy", "")
      and h.get("X-Content-Type-Options") == "nosniff")
check("Unbekannte Adresse gibt 404", req("GET", "/gibtsnicht")[0] == 404)

js = {"Content-Type": "application/json"}
body = json.dumps({"tonie": "unbekannt"})
check("Formular-Anfrage ohne JSON abgelehnt", req("POST", "/api/mischen", body, {"Content-Type": "text/plain"})[0] == 403)
check("Fremde Webseite abgelehnt", req("POST", "/api/mischen", body, {**js, "Origin": "https://boese.example"})[0] == 403)
check("Zu große Anfrage abgelehnt", req("POST", "/api/mischen", "x" * (tm.MAX_BODY + 1), js)[0] == 413)
s, _, b = req("POST", "/api/mischen", body, {**js, "Origin": f"http://127.0.0.1:{port}", "Host": f"127.0.0.1:{port}"})
check("Eigene Seite kommt durch (unbekannter Tonie gibt 400)", s == 400 and b"error" in b)
check("Version gesetzt", tm.VERSION.count(".") == 2)
print(f"{ok} Prüfungen bestanden")
