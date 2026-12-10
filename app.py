"""Spuštění: python app.py. Aplikace využívá pouze standardní knihovnu Pythonu."""
import argparse
from contextlib import closing
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
import sqlite3
from urllib.parse import parse_qs, urlsplit

import model as m

BASE = Path(__file__).resolve().parent
ASSETS = {"/":"index.html", "/index.html":"index.html", "/ui.js":"ui.js", "/style.css":"style.css"}
DEMO_PIN = "2468"


class HallServer(ThreadingHTTPServer):
    request_queue_size = 100


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    def log_message(self, fmt, *args):
        pass

    def send_body(self, status, body, mime, cookie=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def reply(self, status, obj, cookie=None):
        self.send_body(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", cookie)

    def do_GET(self):
        path = urlsplit(self.path)
        if path.path in ASSETS:
            asset = BASE / ASSETS[path.path]
            self.send_body(200, asset.read_bytes(), (mimetypes.guess_type(asset.name)[0] or "text/plain")+"; charset=utf-8")
        elif path.path == "/favicon.ico":
            self.send_body(204, b"", "image/x-icon")
        else:
            self.api("GET",path)

    def do_POST(self):
        self.api("POST",urlsplit(self.path))

    def api(self, method, path):
        try:
            data = {}
            if method == "POST":
                if self.headers.get_content_type() != "application/json":
                    raise m.Problem("Požadavek musí obsahovat JSON.",415)
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 16384:
                    raise m.Problem("Neočekávaná velikost požadavku.",400)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict):
                    raise m.Problem("Neplatné údaje.")
            jar = SimpleCookie(self.headers.get("Cookie",""))
            sid = jar["desk"].value if "desk" in jar else ""
            with closing(m.connect(self.server.db_path)) as db:
                # Ověření dostupnosti, zápis i případná odpověď na opakovaný pokus jsou jedna transakce.
                db.execute("BEGIN IMMEDIATE" if method=="POST" else "BEGIN")
                try:
                    payload, cookie = self.route(db,method,path,data,sid)
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
            self.reply(200,payload,cookie)
        except m.Problem as error:
            self.reply(error.status,{"error":str(error)})
        except (ValueError, UnicodeError):
            self.reply(400,{"error":"Neplatný formát požadavku."})
        except sqlite3.Error:
            self.reply(503,{"error":"Zápis se nedokončil. Zkus akci znovu."})

    def route(self, db, method, path, data, sid):
        key = (method,path.path)
        query = parse_qs(path.query)
        if key == ("GET","/api/config"):
            day, minute = m.clock(db)
            return {"day":m.DAY,"lastDay":m.LAST_DAY,"clockDay":day,"clock":m.hhmm(minute),
                    "courts":[{"sport":s,"court":c,"price":p} for s,c,_,_,p in m.COURTS]}, None
        if key == ("GET","/api/schedule"):
            sport=query.get("sport",["Badminton"])[0]
            day=m.parse_day(query.get("day",[m.DAY])[0])
            return m.schedule(db,sport,day),None
        if key == ("GET","/api/offers"):
            sport=query.get("sport",["Badminton"])[0]
            start=m.parse_time(query.get("start",["17:00"])[0])
            day=m.parse_day(query.get("day",[m.DAY])[0])
            return {"options":m.offers(db,sport,start,day)},None
        if key == ("POST","/api/book"):
            return m.book(db,data),None
        if key == ("POST","/api/recover"):
            return m.recover(db,data),None
        if key == ("POST","/api/login"):
            if data.get("pin") != DEMO_PIN:
                raise m.Problem("Nesprávný PIN recepce.",401)
            new=secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE token=?",(sid,))
            db.execute("INSERT INTO sessions(token) VALUES(?)",(new,))
            return {"signedIn":True},"desk="+new+"; HttpOnly; SameSite=Strict; Path=/"
        if not path.path.startswith("/api/desk/"):
            raise m.Problem("Stránka nebo akce neexistuje.",404)
        session=db.execute("SELECT * FROM sessions WHERE token=?",(sid,)).fetchone()
        if not session:
            raise m.Problem("Přihlas se jako recepční.",401)
        bid=session["selected"]
        if key==("POST","/api/desk/logout"):
            db.execute("DELETE FROM sessions WHERE token=?",(sid,))
            return {},"desk=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/"
        if key==("GET","/api/desk/state"):
            day, minute=m.clock(db)
            return {"clockDay":day,"clock":m.hhmm(minute), "visit":m.details(db,bid) if bid else None},None
        if key==("POST","/api/desk/verify"):
            return m.verify(db,sid,data),None
        if key==("POST","/api/desk/clock"):
            m.set_clock(db,data)
            day, minute=m.clock(db)
            return {"clockDay":day,"clock":m.hhmm(minute),"visit":m.details(db,bid) if bid else None},None
        if key==("GET","/api/desk/ledger"):
            return {"rows":[m.payment_row(r) for r in db.execute("SELECT * FROM payments ORDER BY rowid DESC")]},None
        if key==("GET","/api/desk/payment"):
            tx=query.get("tx",[""])[0]
            p=db.execute("SELECT * FROM payments WHERE tx=?",(tx,)).fetchone()
            if not p:
                raise m.Problem("Transakce nenalezena.",404)
            return m.payment_row(p),None
        if key==("POST","/api/desk/reset"):
            if data.get("confirm") != "novy-test":
                raise m.Problem("Nový test musíš potvrdit.")
            db.execute("UPDATE sessions SET selected=NULL")
            for table in ("history","loans","payments","attempts","bookings"):
                db.execute("DELETE FROM "+table)
            db.execute("UPDATE clock SET day=?,minute=? WHERE id=1",(m.DAY,m.INITIAL_TIME,))
            return {"clockDay":m.DAY,"clock":m.hhmm(m.INITIAL_TIME)},None
        if not bid or data.get("booking") != m.rid(bid):
            raise m.Problem("Nejdřív ověř správnou rezervaci.",409)
        if key==("POST","/api/desk/pay"):
            message=m.post_payment(db,bid,data)
        elif key==("POST","/api/desk/admit"):
            m.admit(db,bid,data)
            message="Vstup povolen."
        elif key==("POST","/api/desk/return"):
            m.give_back(db,bid,data)
            message="Vrácení je zaevidované."
        else:
            raise m.Problem("Akce neexistuje.",404)
        return {"message":message,"visit":m.details(db,bid)},None


def build_server(host,port,path):
    m.initialize(path)
    httpd=HallServer((host,port),Handler)
    httpd.db_path=path
    return httpd


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Ú6 · Rezervace kurtu a recepce")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--db",default=str(BASE/"hala.sqlite3"))
    args=parser.parse_args()
    with build_server("127.0.0.1",args.port,args.db) as server:
        print(f"Otevři http://127.0.0.1:{server.server_port} · testovací PIN recepce {DEMO_PIN}",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
