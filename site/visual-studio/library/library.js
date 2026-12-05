import {createGraph} from "./graph.js";
import {buildLibrary, libraryOptions, words} from "./model.js";

const $ = id => document.getElementById(id);
const state = libraryOptions(location.search);
const w = words[state.lang];
const copy = {
  en:["Library catalogue","Select a node or link to inspect it. Add copy C to see which copies can be lent.","Catalogue graph","Copies available to lend","Add copy C","Register return of copy A","Download Studio model (JSON)","Open full local editor","Import this JSON into Semantic Studio to edit the complete model.","Title","Copies","Loan","belongs to","records a loan for","Library model could not be loaded. Reload to try again."],
  it:["Catalogo della biblioteca","Seleziona un nodo o un collegamento per leggerlo. Aggiungi la copia C e verifica quali copie puoi prestare.","Grafo del catalogo","Copie disponibili per il prestito","Aggiungi la copia C","Registra la restituzione della copia A","Scarica il modello Studio (JSON)","Apri l’editor locale completo","Puoi importare il JSON nello Studio semantico per modificare il modello completo.","Titolo","Copie","Prestito","è una copia di","registra il prestito di","Caricamento del modello non riuscito. Ricarica la pagina per riprovare."],
  "zh-Hans":["图书馆目录","选择节点或关系查看详情。添加副本 C，再看看哪些副本可以借出。","目录图谱","可借副本","添加副本 C","登记副本 A 归还","下载 Studio 模型 (JSON)","打开完整的本地编辑器","将 JSON 导入 Semantic Studio 即可编辑完整模型。","书名","副本","借阅","是该书的副本","记录此副本的借阅","无法加载模型。请刷新后重试。"]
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
    indexFor:node => node.id === "loan-17" ? 0 : node.id === "secret-garden" ? 2 : 1,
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
      $("inspect").textContent = [label(edge.source),edge.source === "loan-17" ? records : belongs,label(edge.target)].join(" ");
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
    const url = new URL(location.href);
    url.searchParams.set("loan",state.returned ? "closed" : "open");
    url.searchParams.set("copies",state.third ? "3" : "2");
    history.replaceState(null,"",url);
    $("editor").href = "/governance" + url.search + "&lesson=library";
    draw();
  }
  $("workspace").hidden=false;
  $("editor").hidden=!(new URL(import.meta.url).pathname.startsWith("/studio-library/"));
  render("secret-garden");
  $("add").addEventListener("click",() => {state.third=true;render("copy-c");});
  $("return").addEventListener("click",() => {state.returned=true;render("loan-17");});
  $("download").addEventListener("click",() => {
    const url=URL.createObjectURL(new Blob([JSON.stringify(library.model,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="library-catalogue.json";a.click();
    setTimeout(() => URL.revokeObjectURL(url),2000);
  });
}
start().catch(() => { $("error").textContent=failed; });
