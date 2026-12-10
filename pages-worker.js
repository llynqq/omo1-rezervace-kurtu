"use strict";
const runtimeUrl = "https://cdn.jsdelivr.net/pyodide/v0.29.3/full/";
let startup;

async function load() {
  importScripts(runtimeUrl + "pyodide.js");
  const python = await loadPyodide({indexURL:runtimeUrl});
  await python.loadPackage("sqlite3");
  await Promise.all(["model.py","pages_api.py"].map(async name => {
    const response = await fetch(name);
    if (!response.ok) throw new Error("Nepodařilo se načíst " + name);
    python.FS.writeFile(name, await response.text());
  }));
  python.runPython("import sys\nsys.path.insert(0, '.')\nfrom pages_api import handle");
  return python;
}

self.onmessage = async ({data}) => {
  try {
    startup ||= load();
    const python = await startup;
    python.globals.set("_request",JSON.stringify(data));
    const result = JSON.parse(python.runPython("handle(_request)"));
    self.postMessage({id:data.id,result});
  } catch (error) {
    console.error(error);
    self.postMessage({id:data.id,error:"Ukázku se nepodařilo načíst. Obnov stránku a ověř připojení k internetu."});
  }
};
