"""Rezervační pravidla ukázkové haly. Časy ukládáme v minutách od půlnoci."""
import json
import re
import secrets
import sqlite3
import string

DAY = "2026-12-10"
INITIAL_TIME = 15 * 60
# sport, kurt, otevření, zavření, hodinová cena v Kč
COURTS = [
    ("Badminton", "B1", 960, 1140, 280),
    ("Badminton", "B2", 1020, 1110, 280),
    ("Badminton", "B3", 1020, 1110, 280),
    ("Tenis", "T1", 960, 1140, 360),
    ("Squash", "S1", 1020, 1080, 220),
]
GEAR = {"K12": "Klíč K12", "R07": "Raketa R07"}


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def hhmm(value):
    return f"{value // 60:02}:{value % 60:02}"


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise Problem("Zadej platný čas ve formátu HH:MM.")
    hours, minutes = map(int, value.split(":"))
    return hours * 60 + minutes


def field(data, name, label, limit=120):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise Problem(f"Zkontroluj pole „{label}“.")
    return value.strip()


def connect(path):
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path):
    db = connect(path)
    try:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS clock(id INTEGER PRIMARY KEY CHECK(id=1), minute INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS bookings(
                id INTEGER PRIMARY KEY, court TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
                name TEXT NOT NULL, contact TEXT NOT NULL, price INTEGER NOT NULL, code TEXT UNIQUE,
                recovery TEXT NOT NULL UNIQUE, entered INTEGER, closed INTEGER, reason TEXT
            );
            CREATE INDEX IF NOT EXISTS booking_slot ON bookings(court, start, end);
            CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY, signature TEXT NOT NULL, result TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, selected INTEGER REFERENCES bookings(id));
            CREATE TABLE IF NOT EXISTS payments(
                tx TEXT PRIMARY KEY, booking INTEGER UNIQUE NOT NULL REFERENCES bookings(id),
                amount INTEGER NOT NULL, currency TEXT NOT NULL, method TEXT NOT NULL, day TEXT NOT NULL,
                minute INTEGER NOT NULL, source TEXT NOT NULL, proof TEXT, operator TEXT
            );
            CREATE TABLE IF NOT EXISTS loans(
                booking INTEGER NOT NULL REFERENCES bookings(id), item TEXT NOT NULL,
                issued INTEGER NOT NULL, returned INTEGER, PRIMARY KEY(booking,item)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_loan_per_item ON loans(item) WHERE returned IS NULL;
            CREATE TABLE IF NOT EXISTS history(
                id INTEGER PRIMARY KEY, booking INTEGER NOT NULL REFERENCES bookings(id),
                minute INTEGER NOT NULL, message TEXT NOT NULL
            );
        """)
        db.execute("INSERT OR IGNORE INTO clock VALUES(1,?)", (INITIAL_TIME,))
    finally:
        db.close()


def now(db):
    return db.execute("SELECT minute FROM clock WHERE id=1").fetchone()[0]


def record(db, bid, message, minute=None):
    db.execute("INSERT INTO history(booking,minute,message) VALUES(?,?,?)",
               (bid, now(db) if minute is None else minute, message))


def rid(bid):
    return f"R{bid:03d}"


def ref(bid):
    return f"P{bid:03d}"


def court_info(court):
    for row in COURTS:
        if row[1] == court:
            return row
    raise Problem("Vyber existující kurt.")


def slot_data(row, start):
    return {"sport": row[0], "court": row[1], "start": hhmm(start), "end": hhmm(start+60), "price": row[4]}


def available(db, row, start):
    if start < row[2] or start+60 > row[3] or start < now(db):
        return False
    if row[1] == "S1":  # Ukázková uzavírka po celou otevírací dobu.
        return False
    return not db.execute("SELECT 1 FROM bookings WHERE court=? AND start<? AND end>? LIMIT 1",
                          (row[1], start+60, start)).fetchone()


def offers(db, sport, start):
    minute = now(db)
    occupied = {}
    for booking in db.execute("SELECT court,start,end FROM bookings"):
        occupied.setdefault(booking["court"], []).append((booking["start"], booking["end"]))
    choices = [(row, t) for row in COURTS if row[0] == sport
               for t in range(row[2], row[3]-59, 60)
               if row[1] != "S1" and t >= minute
               and all(t >= end or t+60 <= begin for begin,end in occupied.get(row[1],()))]
    choices.sort(key=lambda pair: (abs(pair[1]-start), pair[1], int(pair[0][1][1:])))
    return [slot_data(row, t) for row, t in choices]


def confirm(db, bid):
    row = db.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    if not row["code"]:
        alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
        while True:
            code = "K-" + "".join(secrets.choice(alphabet) for _ in range(7))
            if not db.execute("SELECT 1 FROM bookings WHERE code=?", (code,)).fetchone():
                break
        db.execute("UPDATE bookings SET code=? WHERE id=?", (code, bid))
        record(db, bid, "Připraven kód, cena a platební reference. Rezervace potvrzena.")
    else:
        code = row["code"]
    return {"state":"confirmed", "id":rid(bid), "code":code, "ref":ref(bid), "day":DAY,
            **slot_data(court_info(row["court"]), row["start"])}


def book(db, data):
    attempt = field(data, "attempt", "ID pokusu", 100)
    name = field(data, "name", "Jméno")
    contact = field(data, "contact", "E-mail").casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact):
        raise Problem("Zadej e-mail, podle kterého tě může recepce ověřit.")
    row = court_info(data.get("court"))
    start = parse_time(data.get("start"))
    if start % 30:
        raise Problem("Začátek může být v celou nebo v půl.")
    fail = data.get("codeFailure") is True
    signature = json.dumps([name, contact, row[1], start, fail], ensure_ascii=False)
    prev = db.execute("SELECT * FROM attempts WHERE id=?", (attempt,)).fetchone()
    if prev:
        if prev["signature"] != signature:
            raise Problem("Toto ID pokusu už patří jinému zadání.", 409)
        return json.loads(prev["result"])
    if available(db, row, start):
        recovery = secrets.token_urlsafe(24)
        bid = db.execute("""INSERT INTO bookings(court,start,end,name,contact,price,recovery)
                            VALUES(?,?,?,?,?,?,?)""", (row[1], start, start+60, name, contact, row[4], recovery)).lastrowid
        if fail:
            result = {"state":"pending","id":rid(bid),"recovery":recovery}
            record(db, bid, "Termín uložen. První příprava kódu selhala.")
        else:
            result = confirm(db, bid)
    else:
        result = {"state":"busy","options":offers(db, row[0], start)}
    db.execute("INSERT INTO attempts VALUES(?,?,?)", (attempt, signature, json.dumps(result, ensure_ascii=False)))
    return result


def recover(db, data):
    token = field(data, "recovery", "Identifikátor obnovy")
    row = db.execute("SELECT id FROM bookings WHERE recovery=?", (token,)).fetchone()
    if not row:
        raise Problem("Původní pokus o potvrzení se nepodařilo dohledat.", 404)
    return confirm(db, row["id"])


def state(row):
    if row["closed"] is not None:
        return "Uzavřená"
    if row["entered"] is not None:
        return "Otevřená"
    return "Rezervováno" if row["code"] else "Čeká na kód"


def verify(db, token, data):
    # Nové hledání ruší i dříve vybraný záznam, včetně neúspěšného pokusu.
    db.execute("UPDATE sessions SET selected=NULL WHERE token=?", (token,))
    if data.get("mode") == "manual":
        search = str(data.get("query", "")).strip().casefold()
        contact = str(data.get("contact", "")).strip().casefold()
        candidates = db.execute("SELECT * FROM bookings WHERE contact=? AND code IS NOT NULL", (contact,))
        rows = [r for r in candidates if search in {rid(r["id"]).casefold(), r["name"].casefold()}]
    else:
        code = str(data.get("code", "")).strip().upper()
        rows = db.execute("SELECT * FROM bookings WHERE code=?", (code,)).fetchall()
    if len(rows) != 1:
        return {"found":False,"message":"Rezervaci se nepodařilo jednoznačně ověřit. Zkontroluj kód, nebo zadej číslo rezervace a shodný e-mail."}
    db.execute("UPDATE sessions SET selected=? WHERE token=?", (rows[0]["id"], token))
    return {"found":True, "visit":details(db, rows[0]["id"])}


def payment_row(row):
    return {"tx":row["tx"],"id":rid(row["booking"]),"ref":ref(row["booking"]),"amount":row["amount"],
            "currency":row["currency"],"method":row["method"],"day":row["day"],"time":hhmm(row["minute"]),
            "source":row["source"],"proof":row["proof"],"operator":row["operator"]}


def loans(db, bid):
    return [{"id":r["item"],"name":GEAR[r["item"]],"issued":hhmm(r["issued"]),
             "returned":None if r["returned"] is None else hhmm(r["returned"])}
            for r in db.execute("SELECT * FROM loans WHERE booking=? ORDER BY item", (bid,))]


def details(db, bid):
    row = db.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    tx = db.execute("SELECT * FROM payments WHERE booking=?", (bid,)).fetchone()
    entries = db.execute("SELECT minute,message FROM history WHERE booking=? ORDER BY id", (bid,))
    return {"id":rid(bid),"name":row["name"],"state":state(row),"ref":ref(bid),
            **slot_data(court_info(row["court"]), row["start"]), "payment":payment_row(tx) if tx else None,
            "loans":loans(db,bid),"closed":None if row["closed"] is None else hhmm(row["closed"]),
            "reason":row["reason"],"history":[hhmm(r["minute"])+" · "+r["message"] for r in entries]}


def payable_now(row, minute):
    if row["entered"] is None and not row["start"] <= minute < row["end"]:
        raise Problem("Příchod je mimo dobu rezervace. Zkontroluj testovací čas.", 409)


def post_payment(db, bid, data):
    row = db.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    kind = data.get("outcome")
    if kind in {"declined", "unknown"}:
        message = "Pokladna platbu zamítla." if kind=="declined" else "Pokladna neodpověděla."
        record(db, bid, message+" Další platba se nestrhává.")
        return message+" Ověř doklad v pokladně."
    if kind not in {"confirmed","proof"}:
        raise Problem("Vyber výsledek pokladny.")
    tx = field(data, "tx", "ID transakce", 80)
    if data.get("amount") != row["price"] or data.get("ref") != ref(bid) or data.get("currency") != "CZK":
        raise Problem("Nesouhlasí částka, měna nebo reference rezervace. Platba se nezapsala.", 409)
    method = data.get("method")
    if method not in {"karta","hotovost"}:
        raise Problem("Vyber způsob úhrady.")
    proof = field(data,"proof","Číslo dokladu") if kind=="proof" else None
    prior = db.execute("SELECT * FROM payments WHERE tx=? OR booking=?", (tx,bid)).fetchall()
    if prior:
        if len(prior)==1 and (prior[0]["tx"],prior[0]["booking"],prior[0]["method"]) == (tx,bid,method):
            return "Stejná transakce už je u rezervace. Zůstává jediný zápis."
        raise Problem("ID transakce nebo rezervace už patří jiné úhradě. Zkontroluj doklad.", 409)
    payable_now(row, now(db))
    source = "doklad" if proof else "pokladna"
    db.execute("INSERT INTO payments VALUES(?,?,?,?,?,?,?,?,?,?)",
               (tx,bid,row["price"],"CZK",method,DAY,now(db),source,proof,"recepce" if proof else None))
    record(db, bid, f"Úhrada {tx} · {row['price']} Kč · {source}.")
    return "Úhrada je přiřazená k rezervaci."


def admit(db, bid, data):
    row = db.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    if row["entered"] is not None:
        raise Problem("Vstup k této rezervaci už byl využit.", 409)
    payable_now(row, now(db))
    if not db.execute("SELECT 1 FROM payments WHERE booking=?", (bid,)).fetchone():
        raise Problem("Bez doložené úhrady nelze povolit vstup ani vydat vybavení.", 409)
    items = data.get("items")
    if not isinstance(items,list) or any(not isinstance(i,str) or i not in GEAR for i in items) or len(set(items))!=len(items):
        raise Problem("Zkontroluj vydávané kusy.")
    for item in items:
        if db.execute("SELECT 1 FROM loans WHERE item=? AND returned IS NULL", (item,)).fetchone():
            raise Problem(f"{GEAR[item]} už je vypůjčený kus.", 409)
    t = now(db)
    db.execute("UPDATE bookings SET entered=? WHERE id=?", (t,bid))
    db.executemany("INSERT INTO loans VALUES(?,?,?,NULL)", [(bid,i,t) for i in items])
    record(db,bid,"Vstup povolen. Vydáno: "+(", ".join(GEAR[i] for i in items) or "bez vybavení")+".")


def close_visit(db,bid,t,reason):
    changed = db.execute("UPDATE bookings SET closed=?,reason=? WHERE id=? AND entered IS NOT NULL AND closed IS NULL",
                         (t,reason,bid)).rowcount
    if changed:
        record(db,bid,"Návštěva uzavřena · "+reason+".",t)


def give_back(db,bid,data):
    item=field(data,"item","Předmět")
    loan=db.execute("SELECT * FROM loans WHERE booking=? AND item=?", (bid,item)).fetchone()
    if not loan:
        raise Problem("Tento kus nebyl u vybrané návštěvy vydán.", 409)
    if loan["returned"] is not None:
        return
    t=now(db)
    db.execute("UPDATE loans SET returned=? WHERE booking=? AND item=?", (t,bid,item))
    record(db,bid,f"Vráceno: {GEAR[item]}.")
    if not db.execute("SELECT 1 FROM loans WHERE booking=? AND returned IS NULL", (bid,)).fetchone():
        close_visit(db,bid,t,"vše vráceno")


def set_clock(db, data):
    t=parse_time(data.get("time"))
    if t<now(db):
        raise Problem("Hodiny lze posunout jen dopředu.")
    db.execute("UPDATE clock SET minute=? WHERE id=1",(t,))
    ready=db.execute("""SELECT id,end FROM bookings WHERE entered IS NOT NULL AND closed IS NULL AND end<=?
                        AND NOT EXISTS(SELECT 1 FROM loans WHERE booking=bookings.id)""",(t,)).fetchall()
    for row in ready:
        close_visit(db,row["id"],row["end"],"konec termínu")
