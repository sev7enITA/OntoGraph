// The same release builder is used by the browser workshop and the full local editor.
export function libraryOptions(search) {
  const params = new URLSearchParams(search);
  return {
    lang: ["it", "zh-Hans"].includes(params.get("lang")) ? params.get("lang") : "en",
    returned: params.get("loan") === "closed",
    third: params.get("copies") === "3",
  };
}

export const words = {
  en: {title:"The Secret Garden", copy:"Copy", loan:"Loan 17", open:"open", closed:"closed", free:"Available", out:"On loan", titleInfo:"One title shared by all its physical copies.", itemInfo:"Physical copy of The Secret Garden.", loanInfo:"Loan 17 records the borrowing of copy A."},
  it: {title:"Il giardino segreto", copy:"Copia", loan:"Prestito 17", open:"aperto", closed:"chiuso", free:"Disponibile", out:"In prestito", titleInfo:"Un titolo condiviso dalle copie fisiche del libro.", itemInfo:"Copia fisica del Giardino segreto.", loanInfo:"Il prestito 17 registra il ritiro della copia A."},
  "zh-Hans": {title:"秘密花园", copy:"副本", loan:"借阅记录 17", open:"借出", closed:"已归还", free:"可借", out:"已借出", titleInfo:"所有实体副本共享同一个书名。", itemInfo:"《秘密花园》的一册实体书。", loanInfo:"借阅记录 17 对应副本 A。"},
};

export function buildLibrary(seed, {lang, returned, third}) {
  const w = words[lang];
  const model = structuredClone(seed);
  model.domain = "library-lesson";
  const items = [];
  const edges = [];
  const add = (id, label, definition) => items.push({id, kind:"concept", label, definition, owner:model.owner});
  const link = (source, target) => edges.push({source, predicate:"dependsOn", target});
  add("secret-garden", w.title, w.titleInfo);
  const copies = (third ? ["A","B","C"] : ["A","B"]).map(letter => {
    const id = "copy-" + letter.toLowerCase();
    const available = letter !== "A" || returned;
    const label = w.copy + " " + letter;
    add(id, label, w.itemInfo + " " + (available ? w.free : w.out) + ".");
    link(id, "secret-garden");
    return {id, label, available};
  });
  const state = returned ? w.closed : w.open;
  add("loan-17", w.loan + " · " + state, w.loanInfo + " " + state + ".");
  link("loan-17", "copy-a");

  // Keep the original synthetic lending control, evidence and its allow/hold checks.
  model.nodes.push(...items);
  model.edges.push(...edges);
  model.probes.push(...copies.map(copy => ({
    id:"lend-" + copy.id, application:"library-app", rule:"lend-copy",
    facts:{available:copy.available}, expected:copy.available ? "allow" : "hold",
  })));
  return {model, copies, catalogue:{nodes:items, edges}};
}

export async function loadLibrary(options) {
  const response = await fetch("/guide/personal-library.json");
  if (!response.ok) throw new Error("Library model unavailable");
  return buildLibrary(await response.json(), options);
}
