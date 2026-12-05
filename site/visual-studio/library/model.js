// The same release builder is used by the browser workshop and the full local editor.
// Reader IDs belong to fictional patrons in this exercise. Legacy loans have no recorded reader.
export const readers = new Map([["anna", "Anna"], ["luca", "Luca"]]);

function loanToken(status, reader) {
  return reader ? status + "." + reader : status;
}

function readLoan(value) {
  const [status, reader = null, ...extra] = value.split(".");
  if (extra.length || (reader !== null && !readers.has(reader))) return null;
  return {status, reader};
}

export function libraryOptions(search) {
  const params = new URLSearchParams(search);
  const third = params.get("copies") === "3";
  const history = params.getAll("cLoan");
  const valid = history.map(readLoan).every((loan, index) => loan &&
    (loan.status === "closed" || (loan.status === "open" && index === history.length - 1)));
  return {
    cLoans: third && valid ? history : [],
    lang: ["it", "zh-Hans"].includes(params.get("lang")) ? params.get("lang") : "en",
    returned: params.get("loan") === "closed",
    third,
  };
}

const FIRST_C_LOAN = 18;

export function changeCopyCLoan(state, action, reader = null) {
  if (!state.third) throw new Error("Copy C must exist");
  const history = state.cLoans;
  const latest = history.length ? readLoan(history[history.length - 1]) : null;
  const active = latest?.status === "open";
  if (action === "lend") {
    if (active) return {outcome:"alreadyOpen", number:FIRST_C_LOAN + history.length - 1};
    if (reader !== null && !readers.has(reader)) throw new Error("Unknown library reader");
    history.push(loanToken("open", reader));
    return {outcome:"lent", number:FIRST_C_LOAN + history.length - 1};
  }
  if (action !== "return" || !active) throw new Error("An open loan is required for a return");
  history[history.length - 1] = loanToken("closed", latest.reader);
  return {outcome:"returned", number:FIRST_C_LOAN + history.length - 1};
}

export const words = {
  en: {readerInfo:"Library reader.", title:"The Secret Garden", copy:"Copy", loan:"Loan", open:"open", closed:"closed", free:"Available", out:"On loan", titleInfo:"One title shared by all its physical copies.", itemInfo:"Physical copy of The Secret Garden.", loanInfo:"Physical copy for this loan"},
  it: {readerInfo:"Persona iscritta alla biblioteca.", title:"Il giardino segreto", copy:"Copia", loan:"Prestito", open:"aperto", closed:"chiuso", free:"Disponibile", out:"In prestito", titleInfo:"Un titolo condiviso dalle copie fisiche del libro.", itemInfo:"Copia fisica del Giardino segreto.", loanInfo:"Copia fisica associata al prestito"},
  "zh-Hans": {readerInfo:"图书馆读者。", title:"秘密花园", copy:"副本", loan:"借阅记录", open:"借出", closed:"已归还", free:"可借", out:"已借出", titleInfo:"所有实体副本共享同一个书名。", itemInfo:"《秘密花园》的一册实体书。", loanInfo:"此记录对应的副本"},
};

export function buildLibrary(seed, {lang, returned, third, cLoans = []}) {
  const w = words[lang];
  const model = structuredClone(seed);
  model.domain = "library-lesson";
  const items = [];
  const edges = [];
  const add = (id, label, definition) => items.push({id, kind:"concept", label, definition, owner:model.owner});
  const link = (source, target) => edges.push({source, predicate:"dependsOn", target});
  add("secret-garden", w.title, w.titleInfo);
  const loans = cLoans.map(readLoan);
  const unavailable = new Set();
  if (!returned) unavailable.add("A");
  if (loans.some(loan => loan.status === "open")) unavailable.add("C");
  const copies = (third ? ["A","B","C"] : ["A","B"]).map(letter => {
    const id = "copy-" + letter.toLowerCase();
    const available = !unavailable.has(letter);
    const label = w.copy + " " + letter;
    add(id, label, w.itemInfo + " " + (available ? w.free : w.out) + ".");
    link(id, "secret-garden");
    return {id, label, available};
  });
  function addLoan(number, letter, status) {
    const id = "loan-" + number;
    const label = w.loan + " " + number + " · " + w[status];
    add(id, label, w.loanInfo + " · " + w.copy + " " + letter);
    link(id, "copy-" + letter.toLowerCase());
  }
  addLoan(17, "A", returned ? "closed" : "open");
  const history = [];
  if (third) {
    const seenReaders = new Set();
    for (const [index, loan] of loans.entries()) {
      const number = FIRST_C_LOAN + index;
      addLoan(number, "C", loan.status);
      if (loan.reader) {
        const readerId = "reader-" + loan.reader;
        if (!seenReaders.has(readerId)) {
          add(readerId, readers.get(loan.reader), w.readerInfo);
          seenReaders.add(readerId);
        }
        link(readerId, "loan-" + number);
      }
      history.push({number, reader:loan.reader, status:loan.status});
    }
  }

  // Keep the original synthetic lending control, evidence and its allow/hold checks.
  model.nodes.push(...items);
  model.edges.push(...edges);
  model.probes.push(...copies.map(copy => ({
    id:"lend-" + copy.id, application:"library-app", rule:"lend-copy",
    facts:{available:copy.available}, expected:copy.available ? "allow" : "hold",
  })));
  return {model, copies, history, catalogue:{nodes:items, edges}};
}

export async function loadLibrary(options) {
  const response = await fetch("/guide/personal-library.json");
  if (!response.ok) throw new Error("Library model unavailable");
  return buildLibrary(await response.json(), options);
}
