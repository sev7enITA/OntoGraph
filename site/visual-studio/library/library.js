import {createGraph} from "./graph.js";
import {buildLibrary, changeCopyCLoan, libraryOptions, words} from "./model.js?v=circulation-1";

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
    hint:"Lend C, then try lending it again before registering its return.", lend:"Lend copy C", giveBack:"Register return of copy C",
    lent:n => `Loan ${n} opened for copy C.`,
    alreadyOpen:n => `Loan refused. Copy C is already on loan under record ${n}. Register its return before lending it again.`,
    returned:n => `Loan ${n} closed. Copy C is available again.`,
  },
  it: {
    hint:"Presta C, poi prova a prestarla ancora prima di registrarne la restituzione.", lend:"Presta la copia C", giveBack:"Registra la restituzione della copia C",
    lent:n => `Prestito ${n} aperto per la copia C.`,
    alreadyOpen:n => `Prestito rifiutato. La copia C è già in prestito con la scheda ${n}. Registra la restituzione prima di prestarla di nuovo.`,
    returned:n => `Prestito ${n} chiuso. La copia C è di nuovo disponibile.`,
  },
  "zh-Hans": {
    hint:"借出副本 C，在登记归还前尝试再次借出。", lend:"借出副本 C", giveBack:"登记副本 C 归还",
    lent:n => `已为副本 C 建立借阅记录 ${n}。`,
    alreadyOpen:n => `无法再次借出：副本 C 的借阅记录 ${n} 尚未关闭。请先登记归还。`,
    returned:n => `借阅记录 ${n} 已关闭，副本 C 可再次借出。`,
  },
}[state.lang];
const [heading,intro,graphTitle,inventory,add,register,download,editor,help,titleStage,copyStage,loanStage,belongs,records,failed] = copy;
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
    headings:[loanStage,copyStage,titleStage],
    indexFor:node => node.id.startsWith("loan-") ? 0 : node.id === "secret-garden" ? 2 : 1,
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
      $("inspect").textContent = [label(edge.source),edge.source.startsWith("loan-") ? records : belongs,label(edge.target)].join(" ");
    }
  }
  function render(focusId) {
    library = buildLibrary(seed,state);
    selected = ["nodes",library.catalogue.nodes.findIndex(n => n.id === focusId)];
    const {copies} = library;
    $("summary").textContent = inventory + " · " + copies.filter(c => c.available).length + " / " + copies.length;
    $("copies").replaceChildren(...copies.map(c => {
      const item = document.createElement("li");
      item.textContent = c.label + " · " + (c.available ? w.free : w.out);
      return item;
    }));
    $("add").disabled = state.third;
    $("return").disabled = state.returned;
    $("c-actions").hidden = !state.third;
    $("return-c").disabled = !state.cLoans.includes("open");
    const url = new URL(location.href);
    url.searchParams.delete("cLoan");
    for (const status of state.cLoans) url.searchParams.append("cLoan", status);
    url.searchParams.set("loan",state.returned ? "closed" : "open");
    url.searchParams.set("copies",state.third ? "3" : "2");
    history.replaceState(null,"",url);
    $("editor").href = "/governance" + url.search + "&lesson=library";
    draw();
  }
  $("c-hint").textContent = circulation.hint;
  $("lend-c").textContent = circulation.lend;
  $("return-c").textContent = circulation.giveBack;
  function circulationAction(action) {
    const {outcome, number} = changeCopyCLoan(state, action);
    if (outcome !== "alreadyOpen") render("loan-" + number);
    $("loan-feedback").textContent = circulation[outcome](number);
    if (outcome === "returned") $("lend-c").focus();
  }
  $("lend-c").addEventListener("click", () => circulationAction("lend"));
  $("return-c").addEventListener("click", () => circulationAction("return"));
  $("workspace").hidden=false;
  $("editor").hidden = !new URL(import.meta.url).pathname.startsWith("/studio-library/");
  render("secret-garden");
  $("add").addEventListener("click",() => {state.third=true;render("copy-c");$("lend-c").focus();});
  $("return").addEventListener("click",() => {state.returned=true;render("loan-17");});
  $("download").addEventListener("click",() => {
    const url=URL.createObjectURL(new Blob([JSON.stringify(library.model,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="library-catalogue.json";a.click();
    setTimeout(() => URL.revokeObjectURL(url),2000);
  });
}
start().catch(() => { $("error").textContent=failed; });
