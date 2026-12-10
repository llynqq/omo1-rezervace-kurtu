"use strict";
const $ = id => document.getElementById(id);
let config, visit = null, lastBooking = null, recovery = null, attempt = null;
let offerSerial = 0, deskSerial = 0, bookingBusy = false;

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body)
  };
  const response = await fetch("api/" + path, options);
  const value = await response.json();
  if (!response.ok) {
    const error = new Error(value.error || "Požadavek se nepodařil.");
    error.status = response.status;
    throw error;
  }
  return value;
}
function say(id, message = "", error = false) {
  const p = $(id);
  p.textContent = message;
  p.hidden = !message;
  p.classList.toggle("error",error);
}
function guard(id, action) {
  return async event => {
    if (event) event.preventDefault();
    try { await action(); }
    catch (e) { say(id, e.message || "Nepodařilo se spojit s aplikací.", true); }
  };
}
function selectPage(desk) {
  $("bookPage").hidden = desk; $("deskPage").hidden = !desk;
  const selected = desk ? "navDesk" : "navBook";
  for (const id of ["navBook","navDesk"]) {
    if (id === selected) $(id).setAttribute("aria-current","page");
    else $(id).removeAttribute("aria-current");
  }
  if (desk) reloadDesk();
  else refreshOffers().catch(e=>say("bookMsg",e.message,true));
}
function setCourts() {
  $("court").replaceChildren();
  for (const court of config.courts.filter(c=>c.sport === $("sport").value)) {
    $("court").add(new Option(court.court,court.court));
  }
  setPrice();
}
function setPrice() {
  const c = config.courts.find(c=>c.court === $("court").value);
  $("price").textContent = c.price + " Kč";
}
function showOffers(rows, busy=false) {
  const list=document.createDocumentFragment();
  $("offersHeading").textContent = busy ? "Náhradní termíny" : "Volné termíny";
  $("offersHelp").textContent = busy ? "Původní volba zůstala ve formuláři. Vyber náhradu a potvrď ji." : "Pro vybraný sport, od nejbližšího času.";
  $("cancelOffer").hidden = !busy;
  for (const s of rows) {
    const li = document.createElement("li"), button = document.createElement("button");
    button.className = "slot";
    const when = document.createElement("span"), what = document.createElement("span");
    when.textContent = s.start + "–" + s.end + " · " + s.court;
    what.textContent = s.price+" Kč";
    button.append(when,what);
    button.disabled=Boolean(lastBooking || recovery);
    button.onclick = () => {
      $("court").value=s.court; $("start").value=s.start; setPrice(); attempt=null;
      say("bookMsg","Vybráno "+s.court+" v "+s.start+". Potvrď rezervaci.");
      $("book").focus();
    };
    li.append(button); list.append(li);
  }
  if (!rows.length) {
    const li=document.createElement("li");
    li.textContent="Pro tento sport už není volný termín. Můžeš změnit zadání.";
    list.append(li);
  }
  $("options").replaceChildren(list);
}
async function refreshOffers() {
  const serial=++offerSerial;
  const query=new URLSearchParams({sport:$("sport").value,start:$("start").value});
  const result=await api("offers?"+query);
  if (serial===offerSerial) showOffers(result.options);
}
function showConfirmation(row) {
  lastBooking=row; recovery=null;
  $("confirmation").hidden=false; $("bookForm").hidden=true; $("recover").hidden=true;
  $("ticketSlot").textContent=row.sport+" · "+row.court+" · "+row.start+"–"+row.end+" · "+row.price+" Kč";
  $("ticketCode").textContent=row.code;
  $("ticketRef").textContent="Rezervace "+row.id+" · platební reference "+row.ref;
  say("bookMsg"); refreshOffers().catch(e=>say("bookMsg",e.message,true));
}
function freshBooking() {
  lastBooking=null; recovery=null; attempt=null;
  $("confirmation").hidden=true; $("bookForm").hidden=false; $("recover").hidden=true;
  $("codeFail").checked=false;
  say("bookMsg"); refreshOffers().catch(e=>say("bookMsg",e.message,true));
}
async function makeBooking() {
  if (bookingBusy) return;
  bookingBusy=true; $("book").disabled=true;
  const params={court:$("court").value,start:$("start").value,name:$("player").value,contact:$("contact").value,codeFailure:$("codeFail").checked};
  const signature=JSON.stringify(params);
  if (!attempt || attempt.signature!==signature) attempt={signature,id:crypto.randomUUID()};
  try {
    const row=await api("book",{...params,attempt:attempt.id});
    ++offerSerial;
    if(row.state==="confirmed") showConfirmation(row);
    else if(row.state==="pending") {
      recovery=row.recovery; $("bookForm").hidden=true; $("recover").hidden=false;
      say("bookMsg","Termín je uložen pod "+row.id+". Kód se nepodařilo připravit. Zkus dokončit původní rezervaci.",true);
      showOffers([],false); $("offersHelp").textContent="Nejdřív dokonči potvrzení uložené rezervace.";
      $("options").replaceChildren();
    } else {
      attempt=null;
      say("bookMsg","Vybraný termín je nedostupný. Zvol náhradu, nebo uprav zadání.",true);
      showOffers(row.options,true);
    }
  } finally { bookingBusy=false; $("book").disabled=false; }
}
function signedIn(ok) {
  $("loginPanel").hidden=ok; $("deskBody").hidden=!ok; $("logout").hidden=!ok;
  if (!ok) {
    visit=null; $("selected").hidden=true; $("ledger").replaceChildren(); $("ledgerPanel").hidden=true;
    $("visitName").textContent=""; $("paySummary").textContent="";
    $("history").replaceChildren(); $("loanList").replaceChildren();
    for (const id of ["payMsg","loanMsg","findMsg","clockMsg"]) say(id);
  }
}
async function reloadDesk() {
  const serial=++deskSerial;
  try {
    const res=await api("desk/state");
    if(serial!==deskSerial) return;
    signedIn(true); $("wallClock").textContent=res.clock; paintVisit(res.visit);
  } catch(e) {
    if(serial!==deskSerial) return;
    signedIn(false);
    if(e.status!==401) say("loginMsg",e.message,true);
  }
}
function showFindFields() {
  const manual=$("findMode").value==="manual";
  $("manualBox").hidden=!manual; $("codeBox").hidden=manual;
}
function showPayFields() {
  const result=$("outcome").value;
  $("payFields").hidden=["unknown","declined"].includes(result);
  $("proofBox").hidden=result!=="proof";
}
function paintVisit(row) {
  const changed=visit?.id!==row?.id;
  visit=row;
  $("selected").hidden=!row;
  if(changed) {
    for(const id of ["payMsg","loanMsg"]) say(id);
    $("key").checked=false; $("racket").checked=false;
  }
  if(!row) return;
  $("visitName").textContent=row.id+" · "+row.name;
  $("visitSlot").textContent=row.court+" · "+row.start+"–"+row.end+" · "+row.price+" Kč";
  $("visitState").textContent=row.state;
  if(changed) {
    $("tx").value="TX-"+row.id.slice(1); $("reference").value=row.ref;
    $("amount").value=row.price; $("proof").value=""; $("outcome").value="confirmed";
    $("method").value="karta"; showPayFields();
  }
  const p=row.payment;
  $("paySummary").textContent=p? p.tx+" · "+p.amount+" Kč · 1 zápis · "+p.source+" v "+p.time:"0 zápisů";
  const opened=row.state==="Otevřená", reserved=row.state==="Rezervováno";
  $("admit").disabled=!p||!reserved;
  $("admitForm").hidden=!reserved;
  $("admitHint").textContent=p?"Úhrada potvrzena. Označ pouze skutečně vydané kusy.":"Vstup se zpřístupní po ověření úhrady.";
  $("loanSummary").textContent="Otevřené výpůjčky: "+row.loans.filter(x=>!x.returned).length;
  $("loanList").replaceChildren();
  for(const item of row.loans) {
    const li=document.createElement("li"), label=document.createElement("span");
    label.textContent=item.name+(item.returned?" · vráceno v "+item.returned:" · od "+item.issued);
    li.append(label);
    if(opened && !item.returned) {
      const b=document.createElement("button"); b.className="secondary"; b.textContent="Vrátit "+item.name;
      b.onclick=guard("loanMsg",async()=>{
        const r=await api("desk/return",{booking:row.id,item:item.id});
        paintVisit(r.visit); say("loanMsg",r.message);
      });
      li.append(b);
    }
    $("loanList").append(li);
  }
  $("closeSummary").textContent=row.closed?"Uzavření v "+row.closed+" · "+row.reason:"";
  $("history").replaceChildren();
  for(const event of row.history) {
    const li=document.createElement("li"); li.textContent=event; $("history").append(li);
  }
}
async function renderLedger() {
  const res=await api("desk/ledger"); $("ledger").replaceChildren();
  for(const p of res.rows) {
    const li=document.createElement("li"); li.textContent=p.tx+" · "+p.id+" · "+p.amount+" Kč · "+p.time+" · "+p.source+(p.proof?" · "+p.proof:""); $("ledger").append(li);
  }
  if(!res.rows.length) { const li=document.createElement("li"); li.textContent="Zatím žádná úhrada."; $("ledger").append(li); }
}
async function init() {
  config=await api("config");
  $("wallClock").textContent=config.clock;
  for(const sport of new Set(config.courts.map(s=>s.sport))) $("sport").add(new Option(sport,sport));
  setCourts(); await refreshOffers();
  $("navBook").onclick=()=>selectPage(false); $("navDesk").onclick=()=>selectPage(true);
  $("sport").onchange=guard("bookMsg",async()=>{setCourts();attempt=null;await refreshOffers();});
  $("court").onchange=setPrice; $("start").onchange=guard("bookMsg",refreshOffers);
  $("refresh").onclick=guard("bookMsg",refreshOffers); $("bookForm").onsubmit=guard("bookMsg",makeBooking);
  $("recover").onclick=guard("bookMsg",async()=>showConfirmation(await api("recover",{recovery})));
  $("cancelOffer").onclick=()=>{freshBooking();say("bookMsg","Výběr byl ukončen bez nové rezervace.");};
  $("newBooking").onclick=freshBooking;
  $("toDesk").onclick=()=>{$("entryCode").value=lastBooking.code; $("findMode").value="code";showFindFields();selectPage(true);};
  $("loginForm").onsubmit=guard("loginMsg",async()=>{await api("login",{pin:$("pin").value});$("pin").value="";say("loginMsg");await reloadDesk();});
  $("logout").onclick=guard("findMsg",async()=>{await api("desk/logout",{});++deskSerial;signedIn(false);});
  $("findMode").onchange=showFindFields;
  $("findForm").onsubmit=guard("findMsg",async()=>{
    const r=await api("desk/verify",{mode:$("findMode").value,code:$("entryCode").value,query:$("query").value,contact:$("verifyContact").value});
    paintVisit(r.visit||null);say("findMsg",r.found?"Rezervace ověřena.":r.message,!r.found);
  });
  $("clockForm").onsubmit=guard("clockMsg",async()=>{
    const r=await api("desk/clock",{time:$("clock").value});$("wallClock").textContent=r.clock;paintVisit(r.visit);say("clockMsg","Čas nastaven na "+r.clock+".");
  });
  $("outcome").onchange=showPayFields;
  $("payForm").onsubmit=guard("payMsg",async()=>{
    const r=await api("desk/pay",{booking:visit.id,outcome:$("outcome").value,tx:$("tx").value,
      ref:$("reference").value.trim(),amount:Number($("amount").value),currency:"CZK",method:$("method").value,proof:$("proof").value});
    paintVisit(r.visit);say("payMsg",r.message);if(!$("ledgerPanel").hidden)await renderLedger();
  });
  $("admitForm").onsubmit=guard("loanMsg",async()=>{
    const items=[]; if($("key").checked)items.push("K12"); if($("racket").checked)items.push("R07");
    const r=await api("desk/admit",{booking:visit.id,items});paintVisit(r.visit);say("loanMsg",r.message);
  });
  $("showLedger").onclick=guard("clockMsg",async()=>{
    if($("ledgerPanel").hidden){await renderLedger();$("ledgerPanel").hidden=false;}else $("ledgerPanel").hidden=true;
  });
  $("reset").onclick=guard("clockMsg",async()=>{
    if(!confirm("Vymazat zkušební rezervace a úhrady této ukázkové haly a vrátit čas na 15:00?"))return;
    const r=await api("desk/reset",{confirm:"novy-test"}); $("wallClock").textContent=r.clock; $("clock").value="17:00";
    $("ledgerPanel").hidden=true; $("ledger").replaceChildren(); $("entryCode").value="";$("query").value="";$("verifyContact").value="";
    for(const id of ["payMsg","loanMsg","findMsg","clockMsg"])say(id);
    paintVisit(null);freshBooking();selectPage(false);
  });
}
init().catch(e=>say("connection","Aplikaci se nepodařilo načíst. Spusť ji příkazem python app.py a otevři zobrazenou adresu. "+e.message,true));
