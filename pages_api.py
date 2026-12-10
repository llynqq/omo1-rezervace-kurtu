from contextlib import closing
import json
import os
import secrets
import sqlite3
from urllib.parse import parse_qs, urlsplit

import model as m

DEMO_PIN = "2468"


def route(db, method, path, data, sid):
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


DB = "/tmp/hala.sqlite3"
snapshot = None


def restore(saved):
    global snapshot
    if saved == snapshot:
        return
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(DB + suffix)
        except FileNotFoundError:
            pass
    if saved:
        with closing(sqlite3.connect(DB)) as db:
            db.executescript(saved)
    m.initialize(DB)
    snapshot = saved


def handle(raw):
    global snapshot
    request = json.loads(raw)
    restore(request["database"])
    write = request["method"] == "POST"
    result = {"status": 200, "payload": None, "database": None, "sid": None}
    with closing(m.connect(DB)) as db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            payload, cookie = route(db, request["method"], urlsplit(request["path"]),
                                    request["data"], request["sid"])
            db.commit()
        except m.Problem as error:
            db.rollback()
            result.update(status=error.status, payload={"error": str(error)})
        else:
            result["payload"] = payload
            if cookie is not None:
                result["sid"] = cookie.split(";",1)[0].split("=",1)[1]
            if write:
                snapshot = "\n".join(db.iterdump())
                result["database"] = snapshot
    return json.dumps(result, ensure_ascii=False)
