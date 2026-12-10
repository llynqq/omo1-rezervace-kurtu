"""Opakovatelné testy přes HTTP. Každý scénář má novou dočasnou databázi."""
import concurrent.futures
import contextlib
from http.cookiejar import CookieJar
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid

from app import build_server


@contextlib.contextmanager
def test_hall():
    with tempfile.TemporaryDirectory() as tmp:
        with build_server("127.0.0.1",0,Path(tmp)/"test.sqlite3") as server:
            worker=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True)
            worker.start()
            try:
                yield "http://127.0.0.1:"+str(server.server_port)
            finally:
                server.shutdown()
                worker.join()


class Client:
    def __init__(self,url):
        self.url=url
        self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def request(self,path,body=None):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(self.url+"/api/"+path,data=data,headers={"Content-Type":"application/json"})
        try:
            with self.opener.open(req,timeout=10) as r:
                return r.status,json.load(r)
        except urllib.error.HTTPError as error:
            return error.code,json.load(error)

    def ok(self,path,data=None):
        status,result=self.request(path,data)
        if status!=200:
            raise AssertionError((status,result,path))
        return result


class Scenarios(unittest.TestCase):
    def setUp(self):
        hall=test_hall()
        self.url=hall.__enter__()
        self.addCleanup(hall.__exit__,None,None,None)
        self.client=Client(self.url)
        self.client.ok("login",{"pin":"2468"})
        self.guest=Client(self.url)

    @staticmethod
    def form(court="B1",start="17:00",**extras):
        return {"attempt":uuid.uuid4().hex,"name":"Eva Testová","contact":"eva@example.test",
                "court":court,"start":start,**extras}

    def reserve(self,**params):
        return self.guest.ok("book",self.form(**params))

    def clock(self,t):
        return self.client.ok("desk/clock",{"time":t})

    def setup_visit(self):
        r=self.reserve()
        self.assertTrue(self.client.ok("desk/verify",{"code":r["code"]})["found"])
        self.clock("17:00")
        return r

    def paydata(self,r,tx="TX-101",**fields):
        return {"booking":r["id"],"tx":tx,"ref":r["ref"],"amount":280,
                "currency":"CZK","method":"karta","outcome":"confirmed",**fields}

    def admit(self,r,items):
        return self.client.ok("desk/admit",{"booking":r["id"],"items":items})["visit"]

    def return_item(self,r,item):
        return self.client.ok("desk/return",{"booking":r["id"],"item":item})["visit"]

    def test_AK01_bezna_navsteva(self):
        r=self.setup_visit()
        self.assertEqual((r["id"],r["ref"],r["price"]),("R001","P001",280))
        self.client.ok("desk/pay",self.paydata(r))
        self.assertEqual(self.admit(r,["K12"])["state"],"Otevřená")
        self.clock("17:55")
        v=self.return_item(r,"K12")
        self.assertEqual((v["closed"],v["loans"][0]["returned"],v["state"]),("17:55","17:55","Uzavřená"))
        self.assertEqual(len(self.client.ok("desk/ledger")["rows"]),1)

    def test_AK02_soubeh_prekryv_a_opakovani(self):
        forms=[self.form(court="B2"),self.form(court="B2")]
        barrier=threading.Barrier(2)
        def claim(form):
            barrier.wait(timeout=5)
            return Client(self.url).ok("book",form)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result=list(pool.map(claim,forms))
        self.assertCountEqual([v["state"] for v in result],["confirmed","busy"])
        i=next(i for i,v in enumerate(result) if v["state"]=="confirmed")
        self.assertEqual(self.guest.ok("book",forms[i]),result[i])
        self.assertEqual(self.reserve(court="B2",start="17:30")["state"],"busy")
        self.assertEqual(self.guest.request("book",{**forms[i],"court":"B3"})[0],409)

    def test_AK03_poradi_a_prazdna_nabidka(self):
        self.reserve()
        r=self.reserve()
        self.assertEqual([(o["court"],o["start"]) for o in r["options"]],
                         [("B2","17:00"),("B3","17:00"),("B1","16:00"),("B1","18:00")])
        for o in r["options"]:
            self.assertEqual(self.reserve(court=o["court"],start=o["start"])["state"],"confirmed")
        self.assertEqual(self.reserve()["options"],[])

    def test_AK04_rucni_dohledani(self):
        r=self.reserve()
        self.assertFalse(self.client.ok("desk/verify",{"code":"?"})["found"])
        evidence={"mode":"manual","query":r["id"],"contact":"eva@example.test"}
        self.assertEqual(self.client.ok("desk/verify",evidence)["visit"]["court"],"B1")
        self.assertFalse(self.client.ok("desk/verify",{"mode":"manual","query":"Eva Testová"})["found"])
        self.assertIsNone(self.client.ok("desk/state")["visit"])
        self.assertEqual(self.client.request("desk/admit",{"booking":r["id"],"items":[]})[0],409)

    def test_AK05_doklad_a_opozdena_pokladna(self):
        r=self.setup_visit()
        pay=self.paydata(r,"TX-102")
        self.client.ok("desk/pay",{**pay,"outcome":"unknown"})
        self.client.ok("desk/pay",{**pay,"outcome":"proof","proof":"D-17"})
        self.admit(r,[])
        self.client.ok("desk/pay",pay)
        rows=self.client.ok("desk/ledger")["rows"]
        self.assertEqual([(p["tx"],p["amount"],p["proof"],p["time"]) for p in rows],[("TX-102",280,"D-17","17:00")])

    def test_AK06_neprokazana_uhrada(self):
        r=self.setup_visit(); pay=self.paydata(r)
        self.client.ok("desk/pay",{**pay,"outcome":"declined"})
        for wrong in ({"ref":"P999"},{"amount":279},{"currency":"EUR"}):
            self.assertEqual(self.client.request("desk/pay",{**pay,"outcome":"proof","proof":"D-17",**wrong})[0],409)
        self.assertEqual(self.client.request("desk/admit",{"booking":r["id"],"items":["R07"]})[0],409)
        self.assertEqual(self.client.ok("desk/ledger")["rows"],[])
        v=self.client.ok("desk/state")["visit"]
        self.assertEqual((v["state"],v["loans"]),("Rezervováno",[]))

    def test_AK07_castecne_vraceni(self):
        r=self.setup_visit(); self.client.ok("desk/pay",self.paydata(r))
        self.admit(r,["K12","R07"]); self.clock("17:50")
        self.assertEqual(self.return_item(r,"K12")["state"],"Otevřená")
        v=self.clock("18:00")["visit"]
        self.assertEqual((v["state"],[x["id"] for x in v["loans"] if not x["returned"]]),("Otevřená",["R07"]))
        self.clock("18:05"); v=self.return_item(r,"R07")
        self.assertEqual((v["closed"],v["reason"]),("18:05","vše vráceno"))
        self.assertEqual(self.return_item(r,"R07")["history"],v["history"])

    def test_AK08_hranice_casu(self):
        r=self.setup_visit(); self.client.ok("desk/pay",self.paydata(r)); self.admit(r,[])
        self.assertEqual(self.clock("17:59")["visit"]["state"],"Otevřená")
        self.assertEqual(self.clock("18:00")["visit"]["closed"],"18:00")
        v=self.clock("18:01")["visit"]
        self.assertEqual(v["reason"],"konec termínu")
        self.assertEqual(sum("Návštěva uzavřena" in s for s in v["history"]),1)

    def test_AK09_obnova_kodu(self):
        p=self.reserve(codeFailure=True)
        self.assertEqual(p["state"],"pending"); self.assertNotIn("code",p)
        self.assertEqual(self.reserve()["state"],"busy")
        r=self.guest.ok("recover",{"recovery":p["recovery"]})
        self.assertEqual((r["id"],r["ref"],r["price"]),(p["id"],"P001",280))
        self.assertEqual(self.guest.ok("recover",{"recovery":p["recovery"]}),r)

    def test_AK11_pristup_k_platbam(self):
        r=self.setup_visit(); self.client.ok("desk/pay",self.paydata(r,"TX-102"))
        for url in ("desk/ledger","desk/payment?tx=TX-102"):
            status,body=self.guest.request(url)
            self.assertEqual(status,401); self.assertNotIn("TX-102",str(body))
            self.assertEqual(self.client.request(url)[0],200)
        self.client.ok("desk/logout",{}); self.assertEqual(self.client.request("desk/ledger")[0],401)

    def test_kalendar_po_dnech_a_pulhodinach(self):
        day = "2026-12-11"
        def timetable():
            return self.guest.ok("schedule?sport=Badminton&day="+day)
        first = timetable()
        def slot(table,time):
            return table["courts"][0]["slots"][table["starts"].index(time)]
        self.assertEqual(slot(first,"10:00"),"busy")
        self.assertEqual(slot(first,"16:00"),"free")
        self.assertEqual(self.reserve(start="16:00")["state"],"confirmed")
        r=self.reserve(start="16:00",day=day)
        self.assertEqual((r["state"],r["day"]),("confirmed",day))
        after = timetable()
        self.assertEqual(slot(after,"15:30"),"busy")
        self.assertEqual(slot(after,"16:00"),"busy")
        self.assertNotIn("Eva Testová",str(after))
        self.client.ok("desk/verify",{"code":r["code"]})
        self.clock("16:00")
        self.assertEqual(self.client.request("desk/pay",self.paydata(r))[0],409)
        self.client.ok("desk/clock",{"day":day,"time":"16:00"})
        payment=self.client.ok("desk/pay",self.paydata(r))["visit"]["payment"]
        self.assertEqual((payment["day"],payment["time"]),(day,"16:00"))
        self.assertEqual(self.admit(r,[])["state"],"Otevřená")
        self.clock("17:00")
        self.assertEqual(self.client.ok("desk/state")["visit"]["closed"],"17:00")


if __name__=="__main__":
    unittest.main(verbosity=2)
