// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
import {createGraph} from "./graph.js";
import {buildLibrary, changeCopyCLoan, libraryOptions, readers, reservationTokens, reservationWords, reserveCopyC, words} from "./model.js?v=reservations-1";

const $ = id => document.getElementById(id);
const state = libraryOptions(location.search);
const w = words[state.lang];
const copy = {
  en:["Library catalogue","Select a node or link to inspect it. Add copy C to see which copies can be lent.","Catalogue graph","Copies available to lend","Add copy C","Register return of copy A","Download Studio model (JSON)","Open full local editor","Import this JSON into Semantic Studio to edit the complete model.","Title","Copies","Loan","belongs to","records a loan for","Library model could not be loaded. Reload to try again."],
  it:["Catalogo della biblioteca","Seleziona un nodo o un collegamento per leggerlo. Aggiungi la copia C e verifica quali copie puoi prestare.","Grafo del catalogo","Copie disponibili per il prestito","Aggiungi la copia C","Registra la restituzione della copia A","Scarica il modello Studio (JSON)","Apri l’editor locale completo","Puoi importare il JSON nello Studio semantico per modificare il modello completo.","Titolo","Copie","Prestito","è una copia di","registra il prestito di","Caricamento del modello non riuscito. Ricarica la pagina per riprovare."],
  "zh-Hans":["图书馆目录","选择节点或关系查看详情。添加副本 C，再看看哪些副本可以借出。","目录图谱","可借副本","添加副本 C","登记副本 A 归还","下载 Studio 模型 (JSON)","打开完整的本地编辑器","将 JSON 导入 Semantic Studio 即可编辑完整模型。","书名","副本","借阅","是该书的副本","记录此副本的借阅","无法加载模型。请刷新后重试。"]
}[state.lang];
const circulation = {
  en: {
    reader:"Reader", history:"Copy C loan history", unknown:"Reader not recorded", borrowed:"borrowed under", lend:"Lend copy C", giveBack:"Register return of copy C",
    lent:(n, holder) => `Loan ${n} opened. ${holder} has copy C.`,
    alreadyOpen:(n, holder, requester) => `Loan refused for ${requester}. Copy C is already on loan (${n} · ${holder}). Register its return first.`,
    returned:n => `Loan ${n} closed. Copy C is available again.`,
  },
  it: {
    reader:"Lettore", history:"Storico dei prestiti della copia C", unknown:"Lettore non registrato", borrowed:"ha preso in prestito con la scheda", lend:"Presta la copia C", giveBack:"Registra la restituzione della copia C",
    lent:(n, holder) => `Prestito ${n} aperto. La copia C è in prestito a ${holder}.`,
    alreadyOpen:(n, holder, requester) => `Prestito rifiutato per ${requester}. La copia C è già in prestito (scheda ${n} · ${holder}). Registra prima la restituzione.`,
    returned:n => `Prestito ${n} chiuso. La copia C è di nuovo disponibile.`,
  },
  "zh-Hans": {
    reader:"读者", history:"副本 C 借阅历史", unknown:"未记录读者", borrowed:"借阅记录为", lend:"借出副本 C", giveBack:"登记副本 C 归还",
    lent:(n, holder) => `副本 C 已借给 ${holder}，借阅记录为 ${n}。`,
    alreadyOpen:(n, holder, requester) => `${requester} 无法借阅。副本 C 仍在借出中（记录 ${n} · ${holder}），请先登记归还。`,
    returned:n => `借阅记录 ${n} 已关闭，副本 C 可再次借出。`,
  },
}[state.lang];
const holdsText = {
  en:{
    button:"Reserve copy C", title:"Reservations for copy C", stage:"Loans and reservations",
    hint:"Lend C to Anna. Select Luca and reserve it. After its return, try lending C to Sara before Luca collects it.",
    notOnLoan:"A reservation can be placed while copy C is on loan.", ownLoan:"The current borrower already has copy C.",
    duplicate:name => `Copy C already has a reservation for ${name}.`,
    saved:name => `Reserved for ${name}. Pickup becomes possible when copy C is returned.`,
    ready:name => `Copy C has been returned and is ready for ${name} to collect.`,
    denied:(who,name,n) => `Pickup refused for ${who}. ${name} reserved copy C during loan ${n} and has priority.`,
    placed:"placed", during:"placed during", forCopy:"reserves", fromHold:"fulfils", freeCount:"Copies available to any reader",
  },
  it:{
    button:"Prenota la copia C", title:"Prenotazioni della copia C", stage:"Prestiti e prenotazioni",
    hint:"Presta C ad Anna. Seleziona Luca e prenotala. Dopo la restituzione, prova a prestarla a Sara prima del ritiro di Luca.",
    notOnLoan:"Puoi prenotare la copia C mentre è in prestito.", ownLoan:"Chi ha già in prestito C non può prenotarla.",
    duplicate:name => `Esiste già una prenotazione della copia C per ${name}.`,
    saved:name => `Prenotazione registrata per ${name}. Il ritiro sarà possibile quando C rientrerà.`,
    ready:name => `Copia C restituita e pronta per il ritiro di ${name}.`,
    denied:(who,name,n) => `Prestito rifiutato per ${who}. ${name} ha prenotato C durante il prestito ${n} e ha la precedenza.`,
    placed:"ha effettuato", during:"registrata durante", forCopy:"riserva", fromHold:"soddisfa", freeCount:"Copie disponibili per tutti",
  },
  "zh-Hans":{
    button:"预约副本 C", title:"副本 C 的预约", stage:"借阅与预约",
    hint:"将 C 借给 Anna，选择 Luca 并预约。归还后，在 Luca 领取前尝试将 C 借给 Sara。",
    notOnLoan:"副本 C 借出期间可以预约。", ownLoan:"当前借阅人已持有副本 C，不能预约。",
    duplicate:name => `副本 C 已由 ${name} 预约。`, saved:name => `已为 ${name} 预约，归还后可以领取。`,
    ready:name => `副本 C 已归还，等待 ${name} 领取。`,
    denied:(who,name,n) => `${who} 无法借阅。${name} 在借阅记录 ${n} 有效期间预约了副本 C，享有优先领取权。`,
    placed:"提交了", during:"预约时的借阅记录", forCopy:"预约", fromHold:"兑现预约", freeCount:"所有读者均可借的副本",
  },
}[state.lang];
const rw = reservationWords[state.lang];
const [heading,intro,graphTitle,inventory,add,register,download,editor,help,titleStage,copyStage,,belongs,records,failed] = copy;
document.documentElement.lang = state.lang;
document.title = heading + " · OnToGraPh Studio";
for (const [id,label] of Object.entries({heading,intro,"graph-title":graphTitle,"inventory-title":inventory,add,return:register,download,editor,"export-help":help})) $(id).textContent=label;

async function start() {
  const response = await fetch("/guide/personal-library.json");
  if (!response.ok) throw Error();
  const seed = await response.json();
  let selected = ["nodes",0];
  let library;
  const graph = createGraph($("graph"), path => { selected = path; draw(); }, {
    headings:[circulation.reader,holdsText.stage,copyStage,titleStage],
    indexFor:node => {
      if (node.id.startsWith("reader-")) return 0;
      if (node.id.startsWith("loan-") || node.id.startsWith("reservation-")) return 1;
      return node.id === "secret-garden" ? 3 : 2;
    },
  });
  function draw() {
    const {catalogue} = library;
    graph.render({document:catalogue,selection:selected,mode:"all",zh:state.lang==="zh-Hans"});
    const [group,index] = selected;
    if (group === "nodes") {
      const node = catalogue.nodes[index];
      $("inspect").textContent = node.label + " · " + node.definition;
    } else {
      const edge = catalogue.edges[index];
      const label = id => catalogue.nodes.find(node => node.id === id).label;
      const reservationTarget = edge.target.startsWith("reservation-");
      let relation = belongs;
      if (edge.source.startsWith("reader-")) relation = reservationTarget ? holdsText.placed : circulation.borrowed;
      if (edge.source.startsWith("loan-")) relation = reservationTarget ? holdsText.fromHold : records;
      if (edge.source.startsWith("reservation-")) relation = edge.target === "copy-c" ? holdsText.forCopy : holdsText.during;
      $("inspect").textContent = [label(edge.source),relation,label(edge.target)].join(" ");
    }
  }
  function render(focusId) {
    library = buildLibrary(seed,state);
    selected = ["nodes",library.catalogue.nodes.findIndex(n => n.id === focusId)];
    const {copies} = library;
    $("summary").textContent = (library.ready ? holdsText.freeCount : inventory) + " · " + copies.filter(c => c.available).length + " / " + copies.length;
    const activeLoan = library.history.find(loan => loan.status === "open");
    $("copies").replaceChildren(...copies.map(c => {
      const item = document.createElement("li");
      item.textContent = c.label + " · " + (c.available ? w.free : w.out);
      if (c.id === "copy-c" && library.ready) item.textContent = c.label + " · " + rw.held + " " + readers.get(library.ready.reader);
      if (c.id === "copy-c" && activeLoan) item.textContent += " · " + (readers.get(activeLoan.reader) ?? circulation.unknown);
      return item;
    }));
    $("add").disabled = state.third;
    $("return").disabled = state.returned;
    $("c-actions").hidden = !state.third;
    $("return-c").disabled = !activeLoan;
    $("c-history").hidden = !library.history.length;
    $("history-list").replaceChildren(...library.history.map(loan => {
      const item = document.createElement("li");
      item.textContent = [w.loan + " " + loan.number, readers.get(loan.reader) ?? circulation.unknown, w[loan.status]].join(" · ");
      return item;
    }));
    $("reserve-c").disabled = !activeLoan;
    $("hold-history").hidden = !library.holds.length;
    $("hold-list").replaceChildren(...library.holds.map(hold => {
      const item = document.createElement("li");
      item.textContent = [readers.get(hold.reader), rw[hold.status], w.loan + " " + hold.number].join(" · ");
      return item;
    }));
    const url = new URL(location.href);
    url.searchParams.delete("hold");
    for (const token of reservationTokens(state)) url.searchParams.append("hold", token);
    url.searchParams.delete("cLoan");
    for (const loan of state.cLoans) url.searchParams.append("cLoan", loan);
    url.searchParams.set("loan",state.returned ? "closed" : "open");
    url.searchParams.set("copies",state.third ? "3" : "2");
    history.replaceState(null,"",url);
    $("editor").href = "/governance" + url.search + "&lesson=library";
    draw();
  }
  $("reader-label").textContent = circulation.reader;
  $("history-title").textContent = circulation.history;
  for (const [id, name] of readers) $("reader").add(new Option(name, id));
  $("c-hint").textContent = holdsText.hint;
  $("reserve-c").textContent = holdsText.button;
  $("hold-title").textContent = holdsText.title;
  $("lend-c").textContent = circulation.lend;
  $("return-c").textContent = circulation.giveBack;
  function circulationAction(action) {
    const requester = $("reader").value;
    const {outcome, number, hold} = changeCopyCLoan(state, action, requester);
    if (outcome === "priority") {
      $("loan-feedback").textContent = holdsText.denied(readers.get(requester), readers.get(hold.reader), hold.number);
      return;
    }
    if (outcome !== "alreadyOpen") {
      const reservedReturn = outcome === "returned" && library.holds.some(h => h.number === number);
      render((reservedReturn ? "reservation-" : "loan-") + number);
    }
    const loan = library.history[library.history.length - 1];
    const holder = readers.get(loan.reader) ?? circulation.unknown;
    $("loan-feedback").textContent = outcome === "returned" && library.ready
      ? holdsText.ready(readers.get(library.ready.reader)) : circulation[outcome](number, holder, readers.get(requester));
    if (outcome === "returned") $("lend-c").focus();
  }
  $("reserve-c").addEventListener("click", () => {
    const {outcome, hold} = reserveCopyC(state, $("reader").value);
    if (outcome === "reserved") render("reservation-" + hold.number);
    const feedback = $("loan-feedback");
    if (outcome === "reserved") feedback.textContent = holdsText.saved(readers.get(hold.reader));
    else if (outcome === "alreadyReserved") feedback.textContent = holdsText.duplicate(readers.get(hold.reader));
    else feedback.textContent = holdsText[outcome];
  });
  $("lend-c").addEventListener("click", () => circulationAction("lend"));
  $("return-c").addEventListener("click", () => circulationAction("return"));
  $("workspace").hidden=false;
  $("editor").hidden = !new URL(import.meta.url).pathname.startsWith("/studio-library/");
  render("secret-garden");
  $("add").addEventListener("click",() => {state.third=true;render("copy-c");$("reader").focus();});
  $("return").addEventListener("click",() => {state.returned=true;render("loan-17");});
  $("download").addEventListener("click",() => {
    const url=URL.createObjectURL(new Blob([JSON.stringify(library.model,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="library-catalogue.json";a.click();
    setTimeout(() => URL.revokeObjectURL(url),2000);
  });
}
start().catch(() => { $("error").textContent=failed; });
