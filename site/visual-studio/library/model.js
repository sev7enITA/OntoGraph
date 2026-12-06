// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
// The same release builder is used by the browser workshop and the full local editor.
// Reader IDs belong to fictional patrons in this exercise. Legacy loans have no recorded reader.
export const readers = new Map([["anna", "Anna"], ["luca", "Luca"], ["sara", "Sara"]]);

function loanToken(status, reader) {
  return reader ? status + "." + reader : status;
}

function readLoan(value) {
  const [status, reader = null, ...extra] = value.split(".");
  if (extra.length || (reader !== null && !readers.has(reader))) return null;
  return {status, reader};
}

const FIRST_C_LOAN = 18;

function readReservations(tokens, loans) {
  const holds = [];
  const used = new Set();
  for (const token of tokens) {
    const [number, reader, ...extra] = token.split(".");
    const index = Number(number) - FIRST_C_LOAN;
    const origin = loans[index];
    if (extra.length || !Number.isInteger(index) || String(index + FIRST_C_LOAN) !== number ||
        !origin || !readers.has(reader) || origin.reader === reader || used.has(index)) continue;
    const next = loans[index + 1];
    if (next && next.reader !== reader) continue;
    holds.push({number:Number(number), reader});
    used.add(index);
  }
  return holds;
}

export function reservationTokens(state) {
  return (state.reservations ?? []).map(hold => hold.number + "." + hold.reader);
}

function currentReservation(state) {
  const latest = FIRST_C_LOAN + state.cLoans.length - 1;
  return state.reservations?.find(hold => hold.number === latest);
}

export function reserveCopyC(state, reader) {
  if (!readers.has(reader)) throw new Error("Unknown library reader");
  const latest = state.cLoans.at(-1);
  const loan = latest && readLoan(latest);
  if (!state.third || loan?.status !== "open") return {outcome:"notOnLoan"};
  if (loan.reader === reader) return {outcome:"ownLoan"};
  const existing = currentReservation(state);
  if (existing) return {outcome:"alreadyReserved", hold:existing};
  const hold = {number:FIRST_C_LOAN + state.cLoans.length - 1, reader};
  state.reservations.push(hold);
  return {outcome:"reserved", hold};
}

export function libraryOptions(search) {
  const params = new URLSearchParams(search);
  const third = params.get("copies") === "3";
  const history = params.getAll("cLoan");
  const loans = history.map(readLoan);
  const valid = loans.every((loan, index) => loan &&
    (loan.status === "closed" || (loan.status === "open" && index === history.length - 1)));
  return {
    reservations: third && valid ? readReservations(params.getAll("hold"), loans) : [],
    cLoans: third && valid ? history : [],
    lang: ["it", "zh-Hans"].includes(params.get("lang")) ? params.get("lang") : "en",
    returned: params.get("loan") === "closed",
    third,
  };
}

export function changeCopyCLoan(state, action, reader = null) {
  if (!state.third) throw new Error("Copy C must exist");
  const history = state.cLoans;
  const latest = history.length ? readLoan(history[history.length - 1]) : null;
  const active = latest?.status === "open";
  if (action === "lend") {
    if (active) return {outcome:"alreadyOpen", number:FIRST_C_LOAN + history.length - 1};
    if (reader !== null && !readers.has(reader)) throw new Error("Unknown library reader");
    const hold = currentReservation(state);
    if (hold && hold.reader !== reader) return {outcome:"priority", hold};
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

export const reservationWords = {
  en:{noun:"Reservation", pending:"Waiting for return", ready:"Ready for pickup", fulfilled:"Collected", held:"Reserved for"},
  it:{noun:"Prenotazione", pending:"In attesa della restituzione", ready:"Pronta per il ritiro", fulfilled:"Ritirata", held:"Riservata a"},
  "zh-Hans":{noun:"预约", pending:"等待归还", ready:"可领取", fulfilled:"已领取", held:"预留给"},
};

export function buildLibrary(seed, {lang, returned, third, cLoans = [], reservations = []}) {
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
  const lastHold = currentReservation({cLoans, reservations});
  const ready = lastHold && loans.at(-1)?.status === "closed" ? lastHold : null;
  const rw = reservationWords[lang];
  if (ready) unavailable.add("C");
  const copies = (third ? ["A","B","C"] : ["A","B"]).map(letter => {
    const id = "copy-" + letter.toLowerCase();
    const available = !unavailable.has(letter);
    const label = w.copy + " " + letter;
    const status = letter === "C" && ready ? rw.held + " " + readers.get(ready.reader) : (available ? w.free : w.out);
    add(id, label, w.itemInfo + " " + status + ".");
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
  const holds = [];
  const seenReaders = new Set();
  function linkReader(reader, target) {
    const id = "reader-" + reader;
    if (!seenReaders.has(id)) {
      add(id, readers.get(reader), w.readerInfo);
      seenReaders.add(id);
    }
    link(id, target);
  }
  if (third) {
    for (const [index, loan] of loans.entries()) {
      const number = FIRST_C_LOAN + index;
      addLoan(number, "C", loan.status);
      if (loan.reader) linkReader(loan.reader, "loan-" + number);
      history.push({number, reader:loan.reader, status:loan.status});
    }
    for (const hold of reservations) {
      const index = hold.number - FIRST_C_LOAN;
      const next = loans[index + 1];
      const status = next ? "fulfilled" : (loans[index].status === "open" ? "pending" : "ready");
      const id = "reservation-" + hold.number;
      const label = rw.noun + " · " + rw[status];
      add(id, label, [readers.get(hold.reader), w.copy + " C", w.loan + " " + hold.number].join(" · "));
      linkReader(hold.reader, id);
      link(id, "copy-c");
      link(id, "loan-" + hold.number);
      if (next) link("loan-" + (hold.number + 1), id);
      holds.push({...hold, status});
    }
  }

  // Keep the original synthetic lending control, evidence and its allow/hold checks.
  model.nodes.push(...items);
  model.edges.push(...edges);
  model.probes.push(...copies.map(copy => ({
    id:"lend-" + copy.id, application:"library-app", rule:"lend-copy",
    facts:{available:copy.available}, expected:copy.available ? "allow" : "hold",
  })));
  if (holds.length) addPickupRule(model, lastHold, Boolean(ready));
  return {model, copies, history, holds, ready, catalogue:{nodes:items, edges}};
}

function addPickupRule(model, hold, onShelf) {
  const rule = "reserved-pickup";
  const evidence = "reservation-design";
  model.evidence.push({id:evidence, uri:"urn:example:library:reservation-priority:v1",
    excerpt:"A reserved copy can be collected only after its return and only by the reader who reserved it.", sha256:"2c0f624336974cf7fff54f00837c3d600ecc190f0518ea9ff5b1e39520a9d19f", observed_at:model.effective_at, status:"confirmed",
    applicability:"Synthetic circulation policy in the Studio library exercise."});
  for (const [id,label,definition] of [
    ["on-shelf","On shelf","The loan on the reserved copy has closed."],
    ["is-reserver","Reservation holder","The requesting reader owns the pending reservation."],
  ]) {
    model.nodes.push({id, kind:"field", label, definition, owner:model.owner});
    model.edges.push({source:"decision-control", predicate:"dependsOn", target:id});
  }
  model.rules.push({id:rule, control:"decision-control", evidence, applies:{},
    requires:{"on-shelf":true,"is-reserver":true}});
  function probe(id, shelf, reserver) {
    model.probes.push({id, application:"library-app", rule, facts:{"on-shelf":shelf,"is-reserver":reserver},
      expected:shelf && reserver ? "allow" : "hold"});
  }
  probe("pickup-after-return", true, true);
  probe("pickup-before-return", false, true);
  probe("pickup-other-reader", true, false);
  if (hold) {
    for (const reader of readers.keys()) probe("pickup-c-" + reader, onShelf, reader === hold.reader);
  }
}

export async function loadLibrary(options) {
  const response = await fetch("/guide/personal-library.json");
  if (!response.ok) throw new Error("Library model unavailable");
  return buildLibrary(await response.json(), options);
}
