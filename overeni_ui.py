"""Spusť python overeni_ui.py a otevři zobrazenou adresu v prohlížeči."""
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from app import BASE, HallServer, Handler
from model import initialize


class TestPage(Handler):
    def do_GET(self):
        if urlsplit(self.path).path in ("/", "/qa.html"):
            self.send_body(200, (BASE / "overeni_ui.html").read_bytes(), "text/html; charset=utf-8")
        else:
            super().do_GET()

    def do_POST(self):
        if urlsplit(self.path).path == "/qa-result":
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size < 64000:
                self.reply(400, {})
                return
            print(self.rfile.read(size).decode(), flush=True)
            self.reply(200, {"ok": True})
        else:
            super().do_POST()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as working:
        db = Path(working) / "overeni.sqlite3"
        initialize(db)
        with HallServer(("127.0.0.1", 8001), TestPage) as server:
            server.db_path = db
            print("Otevři http://127.0.0.1:8001 a stiskni Spustit ověření.", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
