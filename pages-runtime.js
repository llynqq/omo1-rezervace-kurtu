"use strict";
(() => {
  const notice = document.getElementById("pagesStatus");
  const worker = new Worker("pages-worker.js");
  const pending = new Map();
  const base = location.pathname.replace(/index\.html$/, "").replace(/\/?$/, "/");
  const databaseKey = "rezervace-db-v1:" + base;
  const sessionKey = "rezervace-sid-v1:" + base;
  let next = 0;
  let failure;
  let cachedDatabase = "";
  let cachedSession = "";
  let serial = Promise.resolve();

  worker.onmessage = ({data}) => {
    const request = pending.get(data.id);
    if (!request) return;
    pending.delete(data.id);
    clearTimeout(request.timeout);
    if (data.error) request.reject(new Error(data.error));
    else request.resolve(data.result);
  };
  worker.onerror = () => {
    failure = new Error("Nepodařilo se spustit výukovou databázi.");
    for (const request of pending.values()) {
      clearTimeout(request.timeout);
      request.reject(failure);
    }
    pending.clear();
  };
  function ask(message) {
    return new Promise((resolve,reject) => {
      if (failure) return reject(failure);
      const id = ++next;
      const timeout = setTimeout(() => {
        pending.delete(id);
        reject(new Error("Načítání výukové databáze trvá příliš dlouho. Obnov stránku."));
      }, 45000);
      pending.set(id,{resolve,reject,timeout});
      worker.postMessage({id, ...message});
    });
  }
  function read(storage, key, fallback) {
    try { return (window[storage].getItem(key) ?? fallback); }
    catch { return fallback; }
  }
  function write(storage, key, value) {
    try { window[storage].setItem(key,value); }
    catch { /* Prohlížeč může trvalé úložiště vypnout. */ }
  }
  async function perform(path, options) {
    const reply = await ask({
      path: "/" + path.replace(/^\//, ""),
      method: options?.method || "GET",
      data: options?.body ? JSON.parse(options.body) : {},
      database: read("localStorage",databaseKey,cachedDatabase),
      sid: read("sessionStorage",sessionKey,cachedSession),
    });
    if (reply.database !== null) {
      cachedDatabase = reply.database;
      write("localStorage",databaseKey,cachedDatabase);
    }
    if (reply.sid !== null) {
      cachedSession = reply.sid;
      write("sessionStorage",sessionKey,cachedSession);
    }
    notice.hidden = true;
    return new Response(JSON.stringify(reply.payload),{
      status:reply.status,headers:{"Content-Type":"application/json"}
    });
  }
  window.hallApi = (path,options) => {
    const run = () => navigator.locks
      ? navigator.locks.request(databaseKey, () => perform(path,options))
      : perform(path,options);
    const job = serial.catch(()=>{}).then(run);
    serial = job;
    return job;
  };
})();
