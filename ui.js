"use strict";
const $ = id => document.getElementById(id);
let config, visit = null, lastBooking = null, recovery = null, attempt = null;
let scheduleSerial = 0, deskSerial = 0, bookingBusy = false;
let activeSport, calendar, chosen;
const labels = {free:"Volno", busy:"Obsazeno", closed:"—"};
const explanations = {free:"volný začátek", busy:"obsazeno", closed:"mimo nabídku"};
const localizedDay = new Intl.DateTimeFormat("cs-CZ",{day:"numeric",month:"long",weekday:"long",timeZone:"UTC"});
const shortDay = new Intl.DateTimeFormat("cs-CZ",{day:"numeric",month:"numeric",timeZone:"UTC"});
const numericDay = new Intl.DateTimeFormat("cs-CZ",{day:"numeric",month:"numeric",year:"numeric",timeZone:"UTC"});
const dateFrom = day => new Date(day+"T00:00:00Z");
function timeAfter(start, minutes) {
  const [hours, mins]=start.split(":").map(Number);
  const total=hours*60+mins+minutes;
  return String(Math.floor(total/60)).padStart(2,"0")+":"+String(total%60).padStart(2,"0");
}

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
  else {
    ++deskSerial;
    refreshSchedule().catch(e=>say("scheduleNote",e.message,true));
  }
}
function showClock(res) {
  $("wallClock").textContent=res.clock;
  $("hallDay").textContent=shortDay.format(dateFrom(res.clockDay));
  $("clockDay").value=res.clockDay;
}
function choose(slot, focus=true) {
  if(bookingBusy || lastBooking || recovery || slot.day!==$("day").value || slot.sport!==activeSport) return;
  chosen=slot;
  attempt=null;
  $("bookingFlow").hidden=false;
  $("selection").hidden=false;
  $("bookForm").hidden=false;
  $("offerPanel").hidden=true;
  $("selectedSlot").textContent=slot.sport+" · "+slot.court+" · "+slot.start+"–"+slot.end;
  $("selectedDate").textContent=localizedDay.format(dateFrom(slot.day))+" · 60 minut";
  $("price").textContent=slot.price+" Kč";
  say("bookMsg");
  markSelection();
  if(focus) {
    $("player").focus({preventScroll:true});
    $("bookingPanel").scrollIntoView({block:"nearest"});
  }
}
function markSelection() {
  for(const tile of $("schedule").querySelectorAll(".court-slot")) {
    const same=chosen?.court===tile.dataset.court && chosen.day===calendar.day;
    const picked=same && chosen.start===tile.dataset.start;
    const continued=same && timeAfter(chosen.start,30)===tile.dataset.start;
    tile.classList.toggle("picked",picked);
    tile.classList.toggle("continued",continued);
    if(tile.tagName==="BUTTON")tile.setAttribute("aria-pressed",String(picked));
  }
}
function showSchedule(data) {
  calendar=data;
  const table=$("schedule");
  const head=document.createElement("thead"), row=head.insertRow();
  const courtHead=document.createElement("th");
  courtHead.scope="col"; courtHead.className="court-col"; courtHead.textContent="Kurt"; row.append(courtHead);
  for(const t of data.starts) {
    const th=document.createElement("th");
    th.scope="col"; th.textContent=t; row.append(th);
  }
  const body=document.createElement("tbody");
  for(const c of data.courts) {
    const cells=body.insertRow(), court=document.createElement("th"), cost=document.createElement("small");
    cost.textContent=c.price+" Kč / h";
    court.scope="row"; court.append(c.court,cost); cells.append(court);
    for(let i=0;i<c.slots.length;i++) {
      const state=c.slots[i], start=data.starts[i], end=timeAfter(start,60);
      const tile=document.createElement(state==="free"?"button":"span");
      tile.className="court-slot "+state; tile.dataset.court=c.court;tile.dataset.start=start;
      tile.textContent=labels[state];
      const description=c.court+", "+start+" až "+end+", "+explanations[state];
      tile.title=description;
      if(state==="free") {
        tile.type="button";tile.setAttribute("aria-label",description);
        tile.onclick=()=>choose({sport:activeSport,court:c.court,day:data.day,start,end,price:c.price});
      } else {
        tile.setAttribute("aria-label",description);
      }
      cells.insertCell().append(tile);
    }
  }
  table.style.minWidth=(105+data.starts.length*67)+"px";
  table.replaceChildren(head,body);
  const free=data.courts.some(r=>r.slots.includes("free"));
  say("scheduleNote", free?"":"Pro vybraný sport a den už není volný termín.");
  markSelection();
}
async function refreshSchedule() {
  const serial=++scheduleSerial, day=$("day").value;
  $("prev").disabled=!day || day<=config.day;
  $("next").disabled=!day || day>=config.lastDay;
  const result=await api("schedule?"+new URLSearchParams({sport:activeSport,day}));
  if(serial!==scheduleSerial)return;
  $("scheduleTitle").textContent=activeSport+" · "+localizedDay.format(dateFrom(day));
  showSchedule(result);
}
function changeFilter() {
  if(bookingBusy)return;
  if(!lastBooking && !recovery)clearSelection();
  const table=$("schedule");
  table.closest(".schedule-wrap").scrollLeft=0;
  table.replaceChildren();
  say("scheduleNote","Načítám rozpis…");
  refreshSchedule().catch(e=>say("scheduleNote",e.message,true));
}
function moveDay(direction) {
  if(bookingBusy || !$("day").value)return;
  const day=dateFrom($("day").value);
  day.setUTCDate(day.getUTCDate()+direction);
  $("day").value=day.toISOString().slice(0,10);
  changeFilter();
}
function showOffers(rows) {
  const list=document.createDocumentFragment();
  $("offerPanel").hidden=false;
  for (const s of rows) {
    const li = document.createElement("li"), button = document.createElement("button");
    button.className = "slot";
    const when = document.createElement("span"), what = document.createElement("span");
    when.textContent = s.start + "–" + s.end + " · " + s.court;
    what.textContent = s.price+" Kč";
    button.append(when,what);
    button.onclick=()=>choose({...s,day:s.day||$("day").value});
    li.append(button); list.append(li);
  }
  if (!rows.length) {
    const li=document.createElement("li");
    li.textContent="Pro tento sport už není volný termín. Můžeš změnit zadání.";
    list.append(li);
  }
  $("options").replaceChildren(list);
}
function showConfirmation(row) {
  lastBooking=row; recovery=null; chosen=null;
  $("confirmation").hidden=false; $("selection").hidden=true; $("bookForm").hidden=true;
  $("recover").hidden=true; $("offerPanel").hidden=true;
  $("ticketSlot").textContent=localizedDay.format(dateFrom(row.day))+" · "+row.sport+" · "+row.court+" · "+row.start+"–"+row.end+" · "+row.price+" Kč";
  $("ticketCode").textContent=row.code;
  $("ticketRef").textContent="Rezervace "+row.id+" · platební reference "+row.ref;
  say("bookMsg"); refreshSchedule().catch(e=>say("scheduleNote",e.message,true));
}
function clearSelection() {
  chosen=null;attempt=null;
  $("bookingFlow").hidden=true; $("selection").hidden=true; $("bookForm").hidden=true; $("offerPanel").hidden=true;
  say("bookMsg"); markSelection();
}
function freshBooking() {
  lastBooking=null; recovery=null;
  $("confirmation").hidden=true; $("recover").hidden=true;
  $("codeFail").checked=false;
  clearSelection();
  refreshSchedule().catch(e=>say("scheduleNote",e.message,true));
}
async function makeBooking() {
  if (bookingBusy || !chosen) return;
  bookingBusy=true; $("book").disabled=true;
  const params={court:chosen.court,start:chosen.start,day:chosen.day,name:$("player").value,
    contact:$("contact").value,codeFailure:$("codeFail").checked};
  $("day").disabled=true;
  const signature=JSON.stringify(params);
  if (!attempt || attempt.signature!==signature) attempt={signature,id:crypto.randomUUID()};
  try {
    const row=await api("book",{...params,attempt:attempt.id});
    if(row.state==="confirmed") showConfirmation(row);
    else if(row.state==="pending") {
      recovery=row.recovery; $("bookForm").hidden=true; $("recover").hidden=false; $("offerPanel").hidden=true;
      say("bookMsg","Termín je uložen pod "+row.id+". Kód se nepodařilo připravit. Zkus dokončit původní rezervaci.",true);
      refreshSchedule().catch(e=>say("scheduleNote",e.message,true));
    } else {
      attempt=null;
      say("bookMsg","Vybraný termín je nedostupný. Zvol náhradu, nebo uprav zadání.",true);
      showOffers(row.options);
      refreshSchedule().catch(e=>say("scheduleNote",e.message,true));
    }
  } finally { bookingBusy=false; $("book").disabled=false; $("day").disabled=false; }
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
    signedIn(true); showClock(res); paintVisit(res.visit);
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
  $("visitSlot").textContent=shortDay.format(dateFrom(row.day))+" · "+row.court+" · "+row.start+"–"+row.end+" · "+row.price+" Kč";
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
    const li=document.createElement("li"); li.textContent=p.tx+" · "+p.id+" · "+p.amount+" Kč · "+shortDay.format(dateFrom(p.day))+" "+p.time+" · "+p.source+(p.proof?" · "+p.proof:""); $("ledger").append(li);
  }
  if(!res.rows.length) { const li=document.createElement("li"); li.textContent="Zatím žádná úhrada."; $("ledger").append(li); }
}
async function init() {
  config=await api("config");
  showClock(config);
  for(const id of ["day","clockDay"]) {
    for(let d=dateFrom(config.day);d<=dateFrom(config.lastDay);d.setUTCDate(d.getUTCDate()+1)) {
      $(id).add(new Option(numericDay.format(d),d.toISOString().slice(0,10)));
    }
    $(id).value=config.clockDay;
  }
  activeSport=config.courts[0].sport;
  for(const sport of new Set(config.courts.map(c=>c.sport))) {
    const b=document.createElement("button");
    b.type="button"; b.textContent=sport; b.setAttribute("aria-pressed",String(sport===activeSport));
    b.onclick=()=>{
      if(bookingBusy||sport===activeSport)return;
      activeSport=sport;
      for(const item of $("sports").children)item.setAttribute("aria-pressed",String(item===b));
      changeFilter();
    };
    $("sports").append(b);
  }
  $("navBook").onclick=()=>selectPage(false); $("navDesk").onclick=()=>selectPage(true);
  $("day").onchange=changeFilter;
  $("prev").onclick=()=>moveDay(-1); $("next").onclick=()=>moveDay(1);
  $("refresh").onclick=guard("scheduleNote",refreshSchedule); $("bookForm").onsubmit=guard("bookMsg",makeBooking);
  $("recover").onclick=guard("bookMsg",async()=>showConfirmation(await api("recover",{recovery})));
  for(const id of ["cancelOffer","cancelBooking"])$(id).onclick=()=>{clearSelection();say("scheduleNote","Výběr byl ukončen bez nové rezervace.");};
  $("newBooking").onclick=freshBooking;
  $("toDesk").onclick=()=>{$("entryCode").value=lastBooking.code; $("findMode").value="code";showFindFields();selectPage(true);};
  $("loginForm").onsubmit=guard("loginMsg",async()=>{await api("login",{pin:$("pin").value});$("pin").value="";say("loginMsg");await reloadDesk();});
  $("logout").onclick=guard("findMsg",async()=>{await api("desk/logout",{});++deskSerial;signedIn(false);});
  $("findMode").onchange=showFindFields;
  $("findForm").onsubmit=guard("findMsg",async()=>{
    const serial=++deskSerial;
    const r=await api("desk/verify",{mode:$("findMode").value,code:$("entryCode").value,query:$("query").value,contact:$("verifyContact").value});
    if(serial!==deskSerial)return;
    paintVisit(r.visit||null);say("findMsg",r.found?"Rezervace ověřena.":r.message,!r.found);
  });
  $("clockForm").onsubmit=guard("clockMsg",async()=>{
    const r=await api("desk/clock",{day:$("clockDay").value,time:$("clock").value});showClock(r);paintVisit(r.visit);say("clockMsg","Čas nastaven na "+r.clock+".");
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
    const r=await api("desk/reset",{confirm:"novy-test"}); showClock(r); $("day").value=r.clockDay; $("clock").value="17:00";
    $("ledgerPanel").hidden=true; $("ledger").replaceChildren(); $("entryCode").value="";$("query").value="";$("verifyContact").value="";
    for(const id of ["payMsg","loanMsg","findMsg","clockMsg"])say(id);
    paintVisit(null);freshBooking();selectPage(false);
  });
  await refreshSchedule();
}
init().catch(e=>say("connection","Aplikaci se nepodařilo načíst. Spusť ji příkazem python app.py a otevři zobrazenou adresu. "+e.message,true));
