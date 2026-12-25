"use strict";

const R = JSON.parse(document.getElementById("data").textContent);
const G = R.groups;
const LEVEL = `${+(100 * R.level).toFixed(2)}%`;
const FIRST_ROWS = 24;
const FIRST_ANSWERS = 12;
const FIRST_RESPONSES = 20;
const FIRST_PATTERNS = 10;
const FIRST_DOT_GROUPS = 48;
const MOST_FINDINGS = 7;
const SIDE_BY_SIDE = 3; // Up to this many models stand beside each other.
const VIEWS = { overview: "Overview", responses: "Responses", numbers: "All numbers", method: "Method" };

const manyPrompts = new Set(G.map((g) => g.prompt)).size > 1;
const manyModels = new Set(G.map((g) => g.model)).size > 1;

const state = {
  view: "overview",
  prompt: null, // The prompt in the table of answers by model.
  allPatterns: false,
  arrangement: "groups", // How the dots stand: "groups" or "rows".
  allDots: false,
  picked: null, // The response opened from its dot.
  field: R.fields[0].name,
  group: 0,
  answer: null, // The answer whose responses are shown. NONE + reason for responses without one.
  pattern: null,
  order: "file",
  find: "",
  allRows: false,
  allAnswers: false,
  shown: FIRST_RESPONSES,
};
const NONE = "\u0000";

/* Building the page. Text from responses only ever enters through text nodes, never as HTML. */

function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "style") node.style.cssText = value;
    else if (name === "tip") tooltip(node, value);
    else node.setAttribute(name, value);
  }
  node.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function showTip(content, x, y) {
  const tip = document.getElementById("tip");
  tip.replaceChildren(...[content].flat());
  tip.hidden = !tip.textContent;
  tip.style.left = `${Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8))}px`;
  tip.style.top = `${y + 26 + tip.offsetHeight > innerHeight ? y - tip.offsetHeight - 12 : y + 18}px`;
}

const hideTip = () => { document.getElementById("tip").hidden = true; };

function tooltip(node, text) {
  node.addEventListener("pointermove", (event) => showTip(typeof text === "function" ? text(event) : text, event.clientX, event.clientY));
  node.addEventListener("pointerleave", hideTip);
}

/* An explanation behind a question mark: hover, focus or tap. */
function hint(text) {
  const tip = document.getElementById("tip");
  const node = h("button", { class: "hint", "aria-label": "What is this?", "aria-description": text }, "?");
  const show = () => {
    const box = node.getBoundingClientRect();
    tip.textContent = text;
    tip.hidden = false;
    tip.style.left = `${Math.max(8, Math.min(box.left, innerWidth - tip.offsetWidth - 8))}px`;
    tip.style.top = `${box.bottom + tip.offsetHeight + 8 > innerHeight ? box.top - tip.offsetHeight - 6 : box.bottom + 6}px`;
  };
  const hide = () => { tip.hidden = true; };
  for (const event of ["pointerenter", "focus", "click"]) node.addEventListener(event, show);
  for (const event of ["pointerleave", "blur"]) node.addEventListener(event, hide);
  return node;
}

const titled = (tag, text, help) => h(tag, {}, text, help && hint(help));

function table(head, rows) {
  return h("div", { class: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, head.map((t) => h("th", { scope: "col" }, t)))),
    h("tbody", {}, rows.map((cells) => h("tr", {}, cells)))));
}

const number = (...content) => h("td", { class: "number" }, ...content);

/* Words and numbers */

const percent = (x) => {
  if (x > 0 && x < 0.01) return "<1%";
  if (x > 0.99 && x < 1) return ">99%";
  return `${Math.round(100 * x)}%`;
};
const range = ([lo, hi]) => `${percent(lo)} to ${percent(hi)}`;
const decimal = (x) => (x < 100 ? x.toFixed(1) : String(Math.round(x)));
const points = (x) => {
  const n = Math.round(Math.abs(100 * x));
  return n === 0 ? "0" : `${x > 0 ? "+" : "−"}${n}`;
};
const plural = (n, one) => `${n.toLocaleString("en")} ${one}${n === 1 ? "" : "s"}`;
const reasons = (missing) => Object.entries(missing).map(([reason, n]) => `${reason} ${n}`).join(", ");
const clip = (text, size) => {
  const line = String(text).replace(/\s+/g, " ");
  return line.length > size ? `${line.slice(0, size - 1)}…` : line;
};

/* Reading the report */

const field = (g) => g.fields[state.field];
const isJudged = () => G.some((g) => field(g).errors);
const errorRate = (g) => field(g).errors?.rate ?? null;
/* How many times each answer was judged wrong. A verifier can accept some responses with an answer and reject others. */
const wrongAnswers = (g) => new Map((field(g).errors?.wrong_answers ?? []).map((a) => [a.key, a.count]));
const responses = (g) => R.responses.slice(g.responses[0], g.responses[1]);

function label(g) {
  if (manyPrompts && manyModels) return `${g.prompt} · ${g.model}`;
  return manyPrompts ? g.prompt : g.model;
}

function answerText(key) {
  for (const g of G) {
    const found = field(g).answers.find((a) => a.key === key);
    if (found) return found.text;
  }
  return key;
}

/* The answers that came back most, one per prompt: wrong ones when there is an answer key.
   Dividing by n + 4 keeps a handful of matching responses from outranking a large sample. Without a key there is
   an interval for the share, and its lower end does the same job. */
function strongest(limit) {
  const found = new Map();
  const judged = isJudged();
  G.forEach((g, i) => {
    const f = field(g);
    if (judged && !f.errors) return;
    const top = f.errors ? f.errors.wrong_answers[0] : f.answers[0];
    if (!top || top.count < 2) return;
    const score = f.errors ? top.count / (f.n + 4) : f.top.ci[0];
    if (score > (found.get(g.prompt)?.score ?? 0)) found.set(g.prompt, { score, group: i, answer: top });
  });
  return [...found.values()].sort((a, b) => b.score - a.score).slice(0, limit);
}

const REPEAT = "var(--repeat)";
const RIGHT = "var(--right)";

/* An answer as one block, or as two when a verifier accepted it only some of the time. */
function shades(g, answer, wrong) {
  if (!field(g).errors) return [{ ...answer, paint: answer.key === state.answer ? REPEAT : "var(--rest)" }];
  const bad = wrong.get(answer.key) ?? 0;
  return [{ ...answer, count: answer.count - bad, paint: RIGHT }, { ...answer, count: bad, paint: REPEAT }].filter((x) => x.count);
}

/* Actions. The address holds the view and the group, so Back works and a link can point at a group. */

const address = () => (state.view === "responses" ? `#responses/${state.group}` : `#${state.view}`);

function select(changes) {
  Object.assign(state, { pattern: null, picked: null, shown: FIRST_RESPONSES }, changes);
  const moved = location.hash !== address();
  if (moved) history.pushState(null, "", address());
  draw();
  if (moved) scrollTo(0, 0);
}

function selectGroup(index, answer) {
  const top = field(G[index]).answers[0]?.key ?? null;
  const judged = field(G[index]).errors;
  const next = answer ?? (judged ? judged.wrong_answers[0]?.key ?? top : top);
  select({ view: "responses", group: index, answer: next, allAnswers: false, allPatterns: false });
}

/* From a dot to its text. */
function openResponse(id) {
  const r = R.responses[id];
  const { key, missing } = r.answers[state.field];
  const answer = key ?? NONE + missing;
  const before = responses(G[r.group]).filter((x) => x.index < r.index && (x.answers[state.field].key ?? NONE + x.answers[state.field].missing) === answer).length;
  select({ view: "responses", group: r.group, answer, picked: id, allAnswers: false, allPatterns: false, shown: Math.max(FIRST_RESPONSES, before + 5) });
}

function readAddress() {
  const [view, group] = location.hash.slice(1).split("/");
  if (view === "responses" && G[group] && Number(group) !== state.group) return selectGroup(Number(group));
  state.view = view in VIEWS ? view : G.length === 1 ? "responses" : "overview";
  return draw();
}

/* Overview */

function heading() {
  return h("div", { class: "heading" },
    h("div", {},
      h("h1", {}, R.title),
      h("p", { class: "meta" }, `${plural(R.responses.length, "response")}, ${plural(new Set(G.map((g) => g.prompt)).size, "prompt")}, `
        + `${plural(new Set(G.map((g) => g.model)).size, "model")}`,
      R.note && [". ", h("a", { href: "#method" }, "About this data")])),
    R.fields.length > 1 && h("div", { class: "segmented", role: "group", "aria-label": "What to compare" }, R.fields.map((f) => h("button", {
      "aria-pressed": String(f.name === state.field),
      "data-key": `field-${f.name}`,
      onclick: () => { state.field = f.name; start(); draw(); },
    }, f.name))));
}

function overview() {
  return isJudged() ? [finding(), everyResponse(), modelRates(), h("div", { class: "pair" }, failures(), mistakes()), voting(), groups()]
    : [finding(), everyResponse(), answersByModel(), groups()];
}

const modelNames = () => [...new Set(G.map((g) => g.model))];

/* The wrong answers of one model: all of them, and those that are the most repeated one of their prompt. */
function modelErrors(name) {
  const mine = G.filter((g) => g.model === name && field(g).errors);
  const again = (f) => (f.errors.wrong_answers[0]?.count > 1 ? f.errors.wrong_answers[0].count : 0);
  return {
    name,
    groups: mine,
    rate: R.overall.find((o) => o.model === name && o.field === state.field)?.error_rate ?? (mine.length === 1 ? errorRate(mine[0]) : null),
    wrong: d3.sum(mine, (g) => field(g).errors.wrong),
    repeated: d3.sum(mine, (g) => again(field(g))),
  };
}

/* A study that sets most of its comparisons against one group is about that group. */
function reference() {
  const bases = R.comparisons.filter((c) => c.field === state.field).map((c) => c.baseline);
  const [group, times] = d3.greatest(d3.rollups(bases, (list) => list.length, (i) => i), ([, n]) => n) ?? [];
  if (!(times > 1 && times > bases.length / 2)) return null;
  const [answer] = field(G[group]).answers;
  return answer?.count / G[group].n >= 0.5 ? { group, answer } : null;
}

/* The first thing to know, in one sentence that the numbers below it support. */
function findingText() {
  const count = (n) => n.toLocaleString("en");
  if (!isJudged()) {
    const best = reference() ?? strongest(1)[0];
    if (!best) return { text: "No answer came back twice.", evidence: "Every response gave a different one." };
    const g = G[best.group];
    return {
      text: `Asked ${count(g.n)} times, ${g.model} answered “${clip(best.answer.text, 40)}” ${count(best.answer.count)} times.`,
      evidence: g.text ? `“${clip(g.text, 240)}”` : label(g),
      quoted: Boolean(g.text),
      open: () => selectGroup(best.group, best.answer.key),
    };
  }
  const models = modelNames().map(modelErrors).filter((m) => m.groups.length);
  const share = (m) => m.repeated / m.wrong;
  const same = models.filter((m) => m.wrong >= 20 && share(m) >= 0.5).sort((a, b) => share(b) - share(a))[0];
  const evidence = (m) => `${count(m.repeated)} of its ${count(m.wrong)} wrong answers repeat ${m.groups.length > 1 ? "the most common mistake of their prompt" : "one mistake"}.`;
  if (same) return { text: `When ${same.name} is wrong, ${percent(share(same))} of the time it is the same mistake again.`, evidence: evidence(same) };
  const worst = models.filter((m) => m.rate).sort((a, b) => b.rate.value - a.rate.value)[0];
  const judged = d3.sum(G, (g) => { const e = field(g).errors; return e ? e.right + e.wrong : 0; });
  if (!judged) return { text: "No response could be judged.", evidence: "None of them has an answer to compare with the right one. The reasons are in each prompt." };
  if (!worst?.wrong) return { text: "No wrong answers.", evidence: `In ${count(judged)} judged responses.` };
  return { text: `${worst.name} is wrong ${percent(worst.rate.value)} of the time.`, evidence: evidence(worst) };
}

/* Model names are full of hyphens, where a line would break. */
function unbroken(text) {
  const name = modelNames().filter((n) => text.includes(n)).sort((a, b) => b.length - a.length)[0];
  if (!name) return text;
  const at = text.indexOf(name);
  return [text.slice(0, at), h("span", { class: "whole" }, name), text.slice(at + name.length)];
}

function finding() {
  const { text, evidence, quoted, open } = findingText();
  return h("div", { class: "finding" },
    h("p", { class: "headline" }, unbroken(text)),
    h("p", { class: quoted ? "evidence quoted" : "evidence" }, evidence, open && [" ", h("button", { class: "link", "data-key": "finding", onclick: open }, "Read the answers")]));
}

/* The dots. Shares are counted on every response, also when a dot stands for several. */

const KIND_TEXT = { right: "Correct", repeat: "Same mistake again", other: "Other mistakes", rest: "Not judged", none: "No answer" };
let picture = null; // Kept between drawings, so that the dots can travel instead of starting over.

function dotKinds(dots) {
  const names = isJudged() ? KIND_TEXT : { repeat: "Most common answer", rest: "Other answers", none: "No answer" };
  const present = new Set(dots.map((d) => d.kind));
  return Object.entries(names).filter(([kind]) => present.has(kind));
}

function dotRows(every) {
  const row = (text, has) => ({
    text,
    has,
    share: (groups) => {
      const mine = new Set(groups);
      const here = every.filter((d) => mine.has(d.group));
      return here.length ? here.filter(has).length / here.length : null;
    },
  });
  if (isJudged()) return dotKinds(every).map(([kind, text]) => row(text, (d) => d.kind === kind));
  const counts = d3.rollups(every.filter((d) => d.key !== null), (list) => list.length, (d) => d.key);
  const common = counts.filter(([, n]) => n > 1).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([key]) => key);
  const kept = new Set(common);
  return [
    ...common.map((key) => row(clip(answerText(key), 40), (d) => d.key === key)),
    row("Other answers", (d) => d.key !== null && !kept.has(d.key)),
    row("No answer", (d) => d.key === null),
  ].filter(({ has }) => every.some(has));
}

function dotLayout({ dots, every }, shown) {
  const names = modelNames();
  const judged = isJudged();
  const split = names.length <= SIDE_BY_SIDE && (judged || manyPrompts);
  const panels = split ? names.map((model) => ({ model, groups: shown.filter((i) => G[i].model === model) })).filter((p) => p.groups.length) : [{ groups: shown }];
  const head = judged ? 132 : 48;
  const rows = dotRows(every);
  return (width) => (state.arrangement === "rows" ? rowsLayout(dots, width, { panels, rows, head })
    : clustersLayout(dots, width, { panels, head, cell: split ? 118 : 152, foot: split ? 50 : 72 }));
}

/* The words under a cluster: whose it is, and its number. */
function cellText(g) {
  const f = field(g);
  const split = modelNames().length <= SIDE_BY_SIDE;
  const rate = errorRate(g);
  return {
    name: manyPrompts ? g.prompt : g.model,
    model: manyPrompts && !split ? g.model : null,
    value: f.errors ? (rate ? `${percent(rate.value)} wrong` : "Not judged") : f.top ? `${clip(f.top.text, 14)} ${percent(f.top.share)}` : "No answer",
  };
}

function dotLabel(l) {
  if (l.type === "row") return h("div", { class: "dot-row" }, h("strong", {}, l.text), l.share === null ? " –" : ` ${percent(l.share)}`);
  if (l.type === "head") {
    const { rate, groups: mine } = modelErrors(l.model);
    return h("div", { class: "dot-head" }, h("h2", {}, l.model), rate && [
      h("p", { class: "big" }, percent(rate.value), h("span", {}, "wrong")),
      h("div", { tip: `${LEVEL} interval ${range(rate.ci)}${mine.length > 1 ? `, mean of ${mine.length} prompts` : ""}` }, whisker(rate.value, rate.ci))]);
  }
  const { name, model, value } = cellText(G[l.group]);
  return h("button", { class: "dot-cell", "data-key": `cluster-${l.group}`, onclick: () => selectGroup(l.group) },
    h("strong", {}, name), model && h("span", {}, model), h("span", {}, value));
}

/* What the dot under the pointer said. */
function describeDot(d) {
  const r = R.responses[d.id];
  const value = r.answers[state.field];
  const f = field(G[d.group]);
  const times = d.key === null ? 0 : f.answers.find((a) => a.key === d.key)?.count ?? 0;
  const verdict = { right: "Correct", repeat: isJudged() ? "Wrong" : "", other: "Wrong" }[d.kind];
  return [
    h("strong", {}, d.key === null ? `No answer: ${value.missing}` : clip(answerText(d.key), 60)),
    h("span", { class: "tip-line" }, [verdict, times && `${times} of ${f.n} said this`, `${label(G[d.group])}, #${r.index + 1}`].filter(Boolean).join(" · ")),
    r.text && h("span", { class: "tip-text" }, clip(r.text, 170)),
  ].filter(Boolean);
}

function everyResponse() {
  const all = G.map((_, i) => i).filter((i) => !isJudged() || field(G[i]).errors);
  const shown = state.allDots ? all : all.slice(0, FIRST_DOT_GROUPS);
  const key = `${state.field}|${state.allDots}`;
  if (picture?.key !== key) {
    const { dots, step, every } = toDots(shown, state.field);
    const judged = isJudged();
    picture = {
      key, dots, step, every,
      ...dotPicture({
        dots,
        layout: dotLayout({ dots, every }, shown),
        drawLabel: dotLabel,
        describe: describeDot,
        // The same answer elsewhere: under a key only the same prompt can share it, without one any prompt can.
        same: (a, b) => (a.key === null ? a === b : a.key === b.key && (!judged || G[a.group].prompt === G[b.group].prompt)),
        onpick: (d) => openResponse(d.id),
        entrance: !picture,
      }),
    };
  }
  const { dots, step, show } = picture;
  show(null);
  let pinned = null;
  const chips = dotKinds(dots).map(([kind, text]) => {
    const light = (on) => show(on ? (d) => d.kind === kind : pinned && ((d) => d.kind === pinned));
    return h("button", {
      class: "chip", "aria-pressed": "false", "data-kind": kind,
      onpointerenter: () => light(true), onpointerleave: () => light(false),
      onclick: (event) => {
        pinned = pinned === kind ? null : kind;
        for (const chip of event.currentTarget.parentNode.children) chip.setAttribute("aria-pressed", String(chip.dataset.kind === pinned));
        light(false);
      },
    }, h("i", { class: `chip-${kind}` }), text);
  });
  const arrange = (value) => { state.arrangement = value; draw(); picture.rearrange(); };
  const each = step > 1 ? `One dot stands for ${step} responses.` : "One dot is one response.";
  return h("section", { id: "every" },
    h("div", { class: "section-head" },
      h("div", { class: "chips", role: "group", "aria-label": "Light up" }, chips),
      h("div", { class: "tools" },
        h("div", { class: "segmented", role: "group", "aria-label": "Arrange the dots" },
          [["groups", manyPrompts ? "By prompt" : "By model"], ["rows", isJudged() ? "By outcome" : "By answer"]].map(([value, text]) => h("button", {
            "aria-pressed": String(state.arrangement === value), "data-key": `arrange-${value}`, onclick: () => arrange(value),
          }, text))),
        h("button", { class: "button", "data-key": "save", onclick: savePicture }, "Save picture"))),
    picture.node,
    h("p", { class: "caption" }, `${each} `, state.arrangement === "groups" ? "Dots that touch in one disc gave the same answer. " : "", "Select a dot to read it.",
      all.length > shown.length && [" ", h("button", { class: "link", "data-key": "all-dots", onclick: () => { state.allDots = true; draw(); } }, `Show all ${all.length} groups`)]));
}

/* The dots as a PNG with their title, labels and key, for a paper or a post. */
function savePicture() {
  const [width, margin, ratio] = [1600, 72, 2];
  const { dots } = picture;
  const placed = dotLayout(picture, [...new Set(dots.map((d) => d.group))])(width - 2 * margin);
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  const style = getComputedStyle(document.documentElement);
  const color = (name) => style.getPropertyValue(name).trim();
  const [sans, serif] = ['"Hanken Grotesk", sans-serif', '"Literata", serif'];
  const write = (text, x, y, font, paint = "--ink", align = "left") => {
    [context.font, context.fillStyle, context.textAlign] = [font, color(paint), align];
    context.fillText(text, x, y);
  };
  context.font = `400 52px ${serif}`;
  const lines = [""];
  for (const word of findingText().text.split(" ")) {
    if (context.measureText(`${lines.at(-1)} ${word}`).width > width - 2 * margin - 160) lines.push(word);
    else lines[lines.length - 1] = `${lines.at(-1)} ${word}`.trim();
  }
  const top = margin + 40 + lines.length * 62 + 44;
  const height = top + placed.height + 76 + margin / 2;
  [canvas.width, canvas.height] = [width * ratio, height * ratio];
  context.scale(ratio, ratio);
  context.fillStyle = color("--bg");
  context.fillRect(0, 0, width, height);
  write(R.title, margin, margin + 6, `600 22px ${sans}`, "--muted");
  lines.forEach((line, i) => write(line, margin, margin + 78 + i * 62, `400 52px ${serif}`));
  context.save();
  context.translate(margin, top);
  paintDots(context, dots, (d) => placed.at.get(d), placed.size, () => true);
  for (const l of placed.labels) {
    if (l.type === "row") write(`${l.text}  ${percent(l.share)}`, l.x, l.y + 16, `600 16px ${sans}`);
    else if (l.type === "head") {
      const { rate } = modelErrors(l.model);
      write(l.model, l.x, l.y + 18, `600 20px ${sans}`);
      if (rate) {
        write(`${percent(rate.value)} wrong`, l.x, l.y + 72, `700 48px ${sans}`);
        write(`${LEVEL} interval ${range(rate.ci)}`, l.x, l.y + 100, `400 15px ${sans}`, "--muted");
      }
    } else {
      const { name, model, value } = cellText(G[l.group]);
      [name, model, value].filter(Boolean).forEach((text, i) => write(text, l.x + l.width / 2, l.y + 20 + i * 19, `${i ? 400 : 600} 14px ${sans}`, i ? "--muted" : "--ink", "center"));
    }
  }
  context.restore();
  let x = margin;
  const base = height - margin / 2 - 10;
  for (const [kind, text] of dotKinds(dots)) {
    paintDots(context, [{ kind }], () => [x + 7, base - 5], 6, () => true);
    write(text, x + 22, base, `400 16px ${sans}`, "--muted");
    x += 22 + context.measureText(text).width + 28;
  }
  write(`${picture.step > 1 ? `One dot stands for ${picture.step} responses` : "One dot is one response"}. Made with rottenford`, width - margin, base, `400 16px ${sans}`, "--muted", "right");
  canvas.toBlob((blob) => {
    const link = h("a", { href: URL.createObjectURL(blob), download: `${R.title.toLowerCase().replace(/[^\p{L}\d]+/gu, "-")}.png` });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  });
}

/* With more models than fit beside each other: their error rates on one scale, over the prompts they come from. */
function modelRates() {
  const models = modelNames().map(modelErrors).filter((m) => m.rate).sort((a, b) => b.rate.value - a.rate.value);
  if (models.length <= SIDE_BY_SIDE) return null;
  return h("section", { id: "models" },
    titled("h2", "Error rate by model", `The point is the mean over prompts and the line its ${LEVEL} interval. Each thin tick is one prompt.`),
    h("div", { class: "rates" }, models.map((m) => h("div", { class: "rate" },
      h("span", { class: "name" }, m.name),
      h("span", { class: "rate-line" },
        m.groups.length > 1 && m.groups.filter(errorRate).map((g) => h("i", { style: `left:${100 * errorRate(g).value}%`, tip: `${g.prompt}: ${percent(errorRate(g).value)} wrong` })),
        whisker(m.rate.value, m.rate.ci)),
      h("span", { class: "end" }, percent(m.rate.value))))));
}

/* Each group by how often it is wrong and how much of that is a single mistake. */
function failures() {
  const enough = 5;
  const judged = G.map((g, i) => ({ g, i, e: field(g).errors })).filter((x) => x.e?.rate);
  const points = judged.filter((x) => x.e.wrong >= enough).map((x) => ({ ...x, x: 100 * x.e.rate.value, y: 100 * x.e.dominant.share }));
  const names = [...new Set(judged.map((x) => x.g.model))];
  const shape = (model) => (names.length > 1 && names.length <= 4 ? `dot shape-${names.indexOf(model)}` : "dot shape-0");
  const labels = place(points);
  const extra = h("div", { class: "extra", "aria-hidden": "true" });
  const reveal = (p) => {
    const [[x0, x1], [y0, y1]] = [p.e.rate.ci, p.e.dominant.ci].map((ci) => ci.map((v) => 100 * v));
    const others = points.filter((o) => o !== p && o.g.prompt === p.g.prompt);
    const links = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const o of others) {
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      for (const [name, value] of Object.entries({ x1: p.x, y1: 100 - p.y, x2: o.x, y2: 100 - o.y })) line.setAttribute(name, `${value}%`);
      links.append(line);
    }
    extra.replaceChildren(links, h("i", { style: `left:${x0}%;width:${x1 - x0}%;bottom:${p.y}%;height:1.5px` }), h("i", { style: `bottom:${y0}%;height:${y1 - y0}%;left:${p.x}%;width:1.5px` }));
    const near = new Set([p, ...others].map((o) => `dot-${o.i}`));
    for (const dot of extra.parentNode.querySelectorAll(".dot")) dot.classList.toggle("is-dim", !near.has(dot.dataset.key));
  };
  const conceal = () => {
    extra.replaceChildren();
    for (const dot of extra.parentNode.querySelectorAll(".dot")) dot.classList.remove("is-dim");
  };
  return h("section", { id: "failures" },
    titled("h2", "One mistake, or many?", "Each point is a prompt and a model. Further right, it is wrong more often. Higher up, more of its wrong "
      + `answers are the same one. Pointing at one shows its intervals and a line to the same prompt in the other models. Groups with fewer than ${enough} errors are left out, because their height would be luck.`),
    points.length === 0 ? h("p", { class: "muted" }, `No group has ${enough} errors.`) : h("div", { class: "scatter" },
      h("span", { class: "axis-top" }, "↑ Always the same mistake"),
      h("div", { class: "field" },
        [25, 50, 75].map((v) => [h("i", { class: "across", style: `bottom:${v}%` }), h("i", { class: "up", style: `left:${v}%` })]),
        extra,
        points.map((p) => h("button", {
          onpointerenter: () => reveal(p), onpointerleave: conceal, onfocus: () => reveal(p), onblur: conceal,
          class: shape(p.g.model), style: `left:${p.x}%;bottom:${p.y}%`, "data-key": `dot-${p.i}`, "aria-label": label(p.g),
          tip: `${label(p.g)}: ${percent(p.e.rate.value)} wrong. ${p.e.wrong_answers[0].count} of ${p.e.wrong} mistakes are “${clip(p.e.wrong_answers[0].text, 40)}”`,
          onclick: () => selectGroup(p.i),
        })),
        labels.map((l) => h("span", { class: "dot-label", "aria-hidden": "true", style: `left:${l.left}%;bottom:${l.bottom}%` }, l.text))),
      h("div", { class: "axis-y" }, h("span", {}, "100%"), h("span", {}, "50%"), h("span", {}, "0%")),
      h("div", { class: "axis-x" }, h("span", {}, "0%"), h("span", {}, "Wrong answers →"), h("span", {}, "100%"))),
    names.length > 1 && names.length <= 4 && h("div", { class: "key" }, names.map((n) => h("span", {}, h("b", { class: shape(n) }), n))));
}

/* Names for the most telling points, only where they fit. Sizes are for a plot of about 600 by 340 pixels. */
function place(points) {
  const [width, height] = [600, 340];
  const taken = points.map((p) => [p.x * width / 100 - 7, p.y * height / 100 - 7, 14, 14]);
  const out = [];
  for (const p of [...points].sort((a, b) => b.x * b.y - a.x * a.y)) {
    if (out.length === 9) break;
    const text = clip(manyPrompts ? p.g.prompt : p.g.model, 22);
    const [w, x, y] = [text.length * 7 + 4, p.x * width / 100, p.y * height / 100];
    const spot = [[x + 10, y - 9], [x - 10 - w, y - 9], [x - w / 2, y + 9], [x - w / 2, y - 27]].find(([l, b]) => l >= 0 && l + w <= width && b >= 0 && b + 18 <= height
      && taken.every(([tl, tb, tw, th]) => l + w <= tl || tl + tw <= l || b + 18 <= tb || tb + th <= b));
    if (!spot) continue;
    taken.push([...spot, w, 18]);
    out.push({ text, left: 100 * spot[0] / width, bottom: 100 * spot[1] / height });
  }
  return out;
}

/* Right answers if only the most common of k responses were kept: one thin line per prompt, the mean on top. */
const FAVORITES = {
  right: { text: "Right favorite", more: "Votes end up right", paint: "--right" },
  wrong: { text: "Wrong favorite", more: "Votes end up wrong", paint: "--repeat" },
  unsettled: { text: "Unsettled", more: "Too close to call", paint: "--none" },
};

function voteLines(name) {
  const mine = G.map((g, i) => ({ g, i, vote: field(g).errors?.vote })).filter((x) => x.g.model === name && x.vote?.curve.length);
  const mean = R.overall.find((o) => o.model === name && o.field === state.field)?.vote?.curve ?? mine[0]?.vote.curve ?? [];
  return { name, mine, mean };
}

function votePlot({ mine, mean }) {
  const x = (i) => (100 * i) / (mean.length - 1);
  const path = (curve) => curve.slice(0, mean.length).map((c, i) => `${i ? "L" : "M"}${x(i)} ${100 - 100 * c.value}`).join("");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [key, value] of Object.entries({ viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" })) svg.setAttribute(key, value);
  const line = (curve, kind, group) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", "path");
    node.setAttribute("d", path(curve));
    node.setAttribute("class", `vote-line ${kind}`);
    if (group !== undefined) node.dataset.group = group;
    svg.append(node);
  };
  if (mine.length > 1) for (const { i, vote } of mine) line(vote.curve, `is-${vote.favorite}`, i);
  line(mean, "is-mean");
  const last = mean.length - 1;
  const mark = (i, side) => h("span", { class: `vote-mark ${side}`, style: `left:${x(i)}%;bottom:${100 * mean[i].value}%` }, h("b", {}, percent(mean[i].value)));
  return h("div", { class: "vote-plot" },
    h("div", { class: "axis-y" }, h("span", {}, "100%"), h("span", {}, "50%"), h("span", {}, "0%")),
    h("div", { class: "vote-field" }, h("i", { class: "across", style: "bottom:50%" }), svg, mark(0, "from"), mark(last, "to")),
    h("div", { class: "vote-sizes" }, mean.map((c, i) => h("span", { style: `left:${x(i)}%` }, c.votes))));
}

function voting() {
  const judged = ({ g }) => field(g).errors.right + field(g).errors.wrong > 0;
  const models = modelNames().map(voteLines).filter((m) => m.mean.length > 1 && m.mine.some(judged));
  if (!models.length) return null;
  const light = (event, group) => {
    const panel = event.currentTarget.closest(".vote");
    panel.classList.toggle("is-lit", group !== null);
    for (const node of panel.querySelectorAll(".vote-line")) node.classList.toggle("is-near", node.dataset.group === String(group));
  };
  const several = models.some((m) => m.mine.length > 1);
  const panel = (m) => {
    const [first, last] = [m.mean[0], m.mean.at(-1)];
    const kinds = Object.entries(FAVORITES).map(([kind, words]) => [kind, words, m.mine.filter((x) => x.vote.favorite === kind)]).filter(([, , list]) => list.length);
    return h("div", { class: "vote" },
      h("h3", {}, m.name),
      h("p", { class: "vote-sum", tip: `${LEVEL} intervals: ${range(first.ci)} with one answer, ${range(last.ci)} with a vote of ${last.votes}` },
        `Right ${percent(first.value)} of the time with one answer, ${percent(last.value)} with the most common of ${last.votes}.`),
      votePlot(m),
      h("dl", { class: "vote-kinds" }, kinds.map(([kind, words, list]) => h("div", {},
        h("dt", {}, h("i", { style: `background:var(${words.paint})` }), words.more, several && h("span", { class: "muted" }, ` ${list.length}`)),
        several && manyPrompts && h("dd", {}, list.map(({ g, i }) => h("button", {
          class: "link", "data-key": `vote-${i}`, onclick: () => selectGroup(i),
          onpointerenter: (event) => light(event, i), onpointerleave: (event) => light(event, null),
          onfocus: (event) => light(event, i), onblur: (event) => light(event, null),
        }, g.prompt)))))));
  };
  return h("section", { id: "voting" },
    titled("h2", "Would asking again help?", "Ask k times and keep the most common answer: how often would it be right? Computed from every subset of k of these responses, with ties "
      + "broken at random. Each thin line is a prompt and the thick one is their mean. With enough votes the model’s favorite answer always wins, so asking again pays off in the end only where that answer is right."),
    h("div", { class: "votes", style: `--columns:${Math.min(models.length, SIDE_BY_SIDE)}` }, models.map(panel)));
}

function mistakes() {
  const list = strongest(MOST_FINDINGS);
  return h("section", { id: "findings" },
    titled("h2", "The mistakes that repeat most", "The wrong answer each prompt brings back most, in the model that gave it most. If several models share it, "
      + "read the question first: it may be ambiguous, or the answer key may be wrong."),
    list.length === 0 && h("p", { class: "muted" }, "No wrong answer came back twice."),
    list.map(({ group, answer }) => {
      const g = G[group];
      const { n, errors } = field(g);
      return h("button", {
        class: "mistake", "data-key": `finding-${group}`, tip: g.text && clip(g.text, 260), onclick: () => selectGroup(group, answer.key),
      },
      h("span", {}, h("strong", {}, manyPrompts ? g.prompt : clip(answer.text, 40)), manyModels && h("span", { class: "model" }, g.model)),
      h("span", { class: "said" }, h("b", { class: "is-wrong" }, clip(answer.text, 18)),
        errors.expect.length > 0 && h("span", { class: "muted" }, ` not ${clip(errors.expect[0], 18)}`)),
      h("span", { class: "length-of" }, h("i", { style: `width:${100 * answer.count / n}%` })),
      h("span", { class: "end" }, percent(answer.count / n)));
    }));
}

/* Which model gives which answer. With one model, which prompt does. */
function answersByModel() {
  const prompts = [...new Set(G.map((g) => g.prompt))].filter((p) => G.filter((g) => g.prompt === p).length > 1);
  if (prompts.length && !prompts.includes(state.prompt)) [state.prompt] = prompts;
  const columns = G.map((g, i) => ({ g, i })).filter(({ g }) => (prompts.length ? g.prompt === state.prompt : true) && field(g).answered).slice(0, 12);
  if (columns.length < 2) return null;
  const share = (g, key) => (field(g).answers.find((a) => a.key === key)?.count ?? 0) / field(g).n;
  const best = new Map();
  for (const { g } of columns) for (const a of field(g).answers.slice(0, 20)) best.set(a.key, Math.max(best.get(a.key) ?? 0, a.count / field(g).n));
  const rows = [...best].sort((a, b) => b[1] - a[1]).slice(0, 10).filter(([, top]) => top >= 0.03);
  if (!rows.length) return null;
  const style = getComputedStyle(document.documentElement);
  const token = (name) => style.getPropertyValue(name).trim();
  const heat = d3.interpolateRgb(token("--soft"), token("--repeat"));
  const light = (paint) => { // Relative luminance, as WCAG defines it.
    const { r, g, b } = d3.rgb(paint);
    const [x, y, z] = [r, g, b].map((v) => (v / 255 <= 0.04045 ? v / 3294.6 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * x + 0.7152 * y + 0.0722 * z;
  };
  const contrast = (a, b) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05);
  const ink = (paint) => (contrast(paint, token("--ink")) >= contrast(paint, token("--bg")) ? "var(--ink)" : "var(--bg)");
  return h("section", { id: "answers" },
    h("div", { class: "section-head" },
      titled("h2", prompts.length ? "Who says what" : "Which prompt gets what", "Share of the responses that gave each answer. The ten strongest answers are listed."),
      prompts.length > 1 && h("select", {
        "aria-label": "Prompt", "data-key": "prompt", onchange: (event) => { state.prompt = event.target.value; draw(); },
      }, prompts.map((p) => h("option", { value: p, selected: p === state.prompt ? "" : null }, p)))),
    h("div", { class: "scroll" }, h("table", { class: "heat" },
      h("thead", {}, h("tr", {}, h("td"), columns.map(({ g }) => h("th", { scope: "col" }, prompts.length ? g.model : g.prompt)))),
      h("tbody", {}, rows.map(([key]) => h("tr", {}, h("th", { scope: "row" }, clip(answerText(key), 28)), columns.map(({ g, i }) => {
        const value = share(g, key);
        return h("td", {}, h("button", {
          style: value ? `background:${heat(value)};color:${ink(heat(value))}` : null,
          class: value ? null : "zero", "data-key": `heat-${i}-${key}`, onclick: () => selectGroup(i, value ? key : null),
        }, value ? percent(value) : "0"));
      })))))));
}

/* Every group as a bar. A repeated answer is one wide block, and scattered answers are slivers. */
function groups() {
  const judged = isJudged();
  const names = [...new Set(G.map((g) => g.model))];
  const matrix = manyPrompts && names.length <= 3;
  const value = (g) => (state.order === "error" ? errorRate(g)?.value : field(g).top?.share) ?? -1;
  let rows = matrix ? [...new Set(G.map((g) => g.prompt))].map((p) => names.map((m) => G.findIndex((g) => g.prompt === p && g.model === m))) : G.map((_, i) => [i]);
  rows = rows.filter((row) => row.some((i) => i >= 0 && label(G[i]).toLowerCase().includes(state.find.toLowerCase())));
  if (state.order !== "file") {
    const most = (row) => Math.max(...row.map((i) => (i < 0 ? -1 : value(G[i]))));
    rows.sort((a, b) => most(b) - most(a));
  }
  const total = rows.length;
  if (!state.allRows) rows = rows.slice(0, FIRST_ROWS);
  const cell = (i) => {
    if (i < 0) return h("span");
    const [g, rate] = [G[i], errorRate(G[i])];
    const shown = judged ? rate && percent(rate.value) : field(g).top && percent(field(g).top.share);
    return h("button", { class: "cell", "data-key": `group-${i}`, "aria-label": `${label(g)}: ${shown || "not judged"}`, onclick: () => selectGroup(i) },
      matrix && manyModels && h("span", { class: "model" }, g.model),
      distribution(g), h("span", { class: "end" }, !judged && field(g).top && h("span", { class: "model" }, clip(field(g).top.text, 16)), shown || "–"));
  };
  const name = (i) => h("span", { class: "name" }, manyPrompts ? G[i].prompt : G[i].model, !matrix && manyPrompts && manyModels && h("span", { class: "model" }, G[i].model));
  return h("section", { id: "groups" },
    h("div", { class: "section-head" },
      titled("h2", !manyPrompts ? "Every model" : matrix ? "Every prompt" : "Every prompt and model", "Each bar holds all the responses to one prompt, and each block is one distinct answer. A wide block is an "
        + `answer that kept coming back. Slivers are answers seen once or twice. The number is the ${judged ? "error rate" : "share of the most common answer"}.`),
      groupTools(judged)),
    h("div", { class: "key" },
      judged ? [swatch("--right", "Correct"), swatch("--repeat", "Wrong")] : [swatch("--repeat", "Most common answer"), swatch("--rest", "Other answers")],
      G.some((g) => field(g).n > field(g).answered) && h("span", {}, h("i", { class: "hatched" }), "No answer")),
    h("div", { class: matrix ? "matrix" : "matrix listed", style: matrix ? `--columns:${names.length}` : null },
      matrix && manyModels && h("div", { class: "line head" }, h("span"), names.map((m) => h("span", {}, m))),
      rows.map((row) => h("div", { class: "line" }, name(row.find((i) => i >= 0)), row.map(cell)))),
    total > rows.length && h("button", { class: "button more", "data-key": "all-rows", onclick: () => { state.allRows = true; draw(); } }, `Show all ${total}`));
}

function groupTools(judged) {
  const orders = [["file", "Original order"], ["share", "Most repeated first"], judged && ["error", "Most errors first"]];
  return h("div", { class: "tools" },
    G.length > 8 && h("input", {
      type: "search", placeholder: "Find", "aria-label": "Find a group", "data-key": "find", value: state.find,
      oninput: (event) => { state.find = event.target.value; draw(); },
    }),
    h("select", {
      "aria-label": "Order", "data-key": "order", onchange: (event) => { state.order = event.target.value; draw(); },
    }, orders.filter(Boolean).map(([value, text]) => h("option", { value, selected: value === state.order ? "" : null }, text))));
}

const swatch = (paint, text) => h("span", {}, h("i", { style: `background:var(${paint})` }), text);

function byModel() {
  const rows = R.overall.filter((o) => o.field === state.field);
  if (!rows.length || !isJudged()) return null;
  const estimate = (x) => number(x ? [h("strong", {}, percent(x.value)), ` (${range(x.ci)})`, whisker(x.value, x.ci)] : "–");
  return h("section", { id: "by-model" },
    titled("h2", "By model", "Means over prompts, every prompt weighing the same. The first interval is about these prompts "
      + "only. The second treats them as a random sample of similar prompts, which holds only if they were drawn that way."),
    table(["Model", "Prompts", "Mean error rate", "For prompts like these", "Mean share of the top answer",
      "Prompts where most errors are the same", "No answer"],
    rows.map((o) => [
      number(h("strong", {}, o.model)), number(o.prompts), estimate(o.error_rate),
      number(o.error_rate?.ci_like_these ? range(o.error_rate.ci_like_these) : "needs 10 prompts"),
      estimate(o.top), number(o.error_kinds.systematic || 0), number(reasons(o.missing) || "0"),
    ])));
}

const KINDS = {
  systematic: "Mostly the same error",
  recurring: "A few errors recur",
  scattered: "Scattered",
  unsettled: "Unsettled",
  none: "",
};

function everyGroup() {
  const judged = isJudged();
  const size = field(G[0]).distinct.at_common_size.m;
  const estimate = (x, text) => number(x ? [text && `${clip(text, 16)} `, h("strong", {}, percent(x.value ?? x.share)), ` (${range(x.ci)})`, whisker(x.value ?? x.share, x.ci)] : "–");
  return h("section", { id: "table" },
    titled("h2", "By group", `Parentheses are ${LEVEL} intervals. Effective answers: as varied as this many equally likely answers. `
      + `Distinct in ${size}: different answers expected in ${size} responses, so that groups of different sizes compare.`),
    table(["Prompt", "Model", "Responses", judged && "Error rate", judged && "Errors", "Most common answer", "Two responses match", "Effective answers", `Distinct in ${size}`, "No answer"].filter(Boolean),
      G.map((g, i) => {
        const f = field(g);
        const effective = f.effective && (f.effective.value === null ? `over ${decimal(f.effective.ci[0])}` : decimal(f.effective.value));
        return [
          h("td", {}, h("button", { onclick: () => selectGroup(i) }, g.prompt)), number(g.model), number(f.n),
          judged && estimate(errorRate(g)), judged && number(f.errors ? KINDS[f.errors.kind] : "Not judged"),
          estimate(f.top, f.top?.text), estimate(f.agreement), number(effective ?? "–"),
          number(decimal(f.distinct.at_common_size.expected ?? 0)), number(f.n - f.answered),
        ].filter(Boolean);
      })));
}

function distribution(g) {
  const f = field(g);
  const wrong = wrongAnswers(g);
  const list = f.answers.flatMap((a, i) => (f.errors ? shades(g, a, wrong) : { ...a, paint: i === 0 && a.count > 1 ? REPEAT : "var(--rest)" }));
  if (f.errors) list.sort((a, b) => (a.paint === REPEAT) - (b.paint === REPEAT));
  const bar = h("span", { class: "bar", "aria-hidden": "true" });
  let rare = 0;
  let rareAnswers = 0;
  for (const a of list) {
    if (a.count / f.n < 0.006 && a.paint !== RIGHT) {
      rare += a.count;
      rareAnswers += 1;
      continue;
    }
    bar.append(h("i", {
      style: `flex:${a.count};background:${a.paint}`, tip: `${clip(a.text, 80)}: ${a.count} of ${f.n}`,
    }));
  }
  if (rare) {
    const paint = f.errors ? "var(--repeat)" : "var(--rest)";
    bar.append(h("i", {
      style: `flex:${rare};opacity:.6;background:repeating-linear-gradient(90deg,${paint} 0 2px,transparent 2px 3px)`,
      tip: `${rareAnswers} rarer answers: ${rare} of ${f.n}`,
    }));
  }
  const none = f.n - f.answered;
  if (none) bar.append(h("i", { class: "hatched", style: `flex:${none}`, tip: `No answer: ${reasons(f.missing)}` }));
  return bar;
}

function whisker(value, [lo, hi]) {
  return h("span", { class: "whisker", "aria-hidden": "true" },
    h("b", { style: `left:${100 * lo}%;width:${100 * (hi - lo)}%` }), h("u", { style: `left:${100 * value}%` }));
}

/* A difference with its interval, around a line at zero. Gray when the interval includes zero. */
function gap({ difference, ci: [lo, hi] }) {
  const at = (v) => 50 + 50 * v;
  return h("span", { class: `whisker gap${lo <= 0 && hi >= 0 ? " is-open" : ""}`, "aria-hidden": "true" },
    h("s"), h("b", { style: `left:${at(lo)}%;width:${at(hi) - at(lo)}%` }), h("u", { style: `left:${at(difference)}%` }));
}

/* Responses of one group */

function detail() {
  const g = G[state.group];
  const f = field(g);
  const e = f.errors;
  const reader = R.fields.find((x) => x.name === state.field).by_model;
  return [
    h("div", { class: "picker" }, picker("Prompt", "prompt", "model"), picker("Model", "model", "prompt")),
    h("section", { id: "responses", class: "columns" },
      h("div", {},
        !g.text && h("p", { class: "meta" }, conditions(g)),
        g.text && h("details", { class: "asked" }, h("summary", {}, clip(g.text, 200)), h("p", {}, g.text), h("p", { class: "meta" }, conditions(g))),
        e && e.expect.length > 0 && h("p", { class: "meta" }, "Answer key: ", h("strong", {}, e.expect.join(" or "))),
        (g.notes.length > 0 || reader) && h("ul", { class: "warnings" }, g.notes.map((n) => h("li", {}, n)),
          reader && h("li", {}, `“${state.field}” was read by the model ${reader}. Its mistakes count here as answers.`)),
        groupDots(),
        h("dl", { class: "stats" }, facts(f).map(([name, value, why, estimate]) => h("div", {},
          h("dt", {}, name, hint(why)), h("dd", {}, value), estimate && h("dd", {}, whisker(estimate.value ?? estimate.share, estimate.ci))))),
        answers(g, f)),
      reading(g, f)),
    patterns(),
  ];
}

/* The responses of this group as dots, with the chosen answer lit. */
function groupDots() {
  const { dots } = toDots([state.group], state.field);
  const chosen = state.answer?.startsWith(NONE)
    ? (d) => d.key === null && R.responses[d.id].answers[state.field].missing === state.answer.slice(1) : (d) => d.key === state.answer;
  const small = dotPicture({
    dots, describe: describeDot, onpick: (d) => openResponse(d.id), same: (a, b) => (a.key === null ? a === b : a.key === b.key), drawLabel: () => h("span"),
    layout: (width) => ({ ...clustersLayout(dots, width, { panels: [{ groups: [state.group] }], cell: width, foot: 0, head: 0 }), labels: [] }),
  });
  if (!state.pattern && state.answer && dots.some(chosen)) small.show(chosen);
  if (state.pattern) {
    const [from] = G[state.group].responses;
    const having = new Set(state.pattern.responses.map((i) => from + i));
    small.show((d) => having.has(d.id));
  }
  return h("div", { class: "group-dots" }, small.node);
}

/* Changes one side of the group and keeps the other when that pair exists. */
function picker(name, side, other) {
  const now = G[state.group];
  const values = [...new Set(G.map((g) => g[side]))];
  if (values.length < 2) return h("span", {}, h("span", { class: "muted" }, name), h("strong", {}, now[side]));
  const go = (value) => {
    const exact = G.findIndex((g) => g[side] === value && g[other] === now[other]);
    selectGroup(exact >= 0 ? exact : G.findIndex((g) => g[side] === value));
  };
  return h("label", {}, h("span", { class: "muted" }, name),
    h("select", { "data-key": `pick-${side}`, onchange: (event) => go(event.target.value) },
      values.map((v) => h("option", { value: v, selected: v === now[side] ? "" : null }, v))));
}

function conditions(g) {
  const parts = [plural(g.n, "response")];
  if (g.from) {
    const [from, to] = [g.from.slice(0, 10), g.to.slice(0, 10)];
    parts[0] += from === to ? `, ${from}` : `, ${from} to ${to}`;
  }
  const returned = Object.keys(g.model_returned);
  if (returned.length) parts.push(`Model reported by the API: ${returned.join(", ")}`);
  const settings = Object.entries(g.params).map(([k, v]) => `${k} ${typeof v === "object" ? JSON.stringify(v) : v}`);
  if (settings.length) parts.push(`Settings: ${settings.join(", ")}`);
  if (g.cost_usd) parts.push(`Cost: $${g.cost_usd.toFixed(4)}`);
  return `${parts.map((part) => part.replace(/\.$/, "")).join(". ")}.`;
}

function facts(f) {
  const { top, agreement, effective, distinct, errors: e } = f;
  const out = [];
  if (e?.rate) {
    out.push(["Wrong", percent(e.rate.value), `${e.wrong} of ${e.wrong + e.right} judged. ${LEVEL} interval ${range(e.rate.ci)}.`, e.rate]);
  }
  if (e?.wrong) {
    const [worst] = e.wrong_answers;
    const verdict = {
      systematic: "Most errors are this same one.",
      recurring: "Some errors keep coming back, and none is the majority.",
      scattered: "No single error makes up a fifth of them.",
      unsettled: `It makes up ${range(e.dominant.ci)} of all errors, which leaves the kind of error open.`,
    }[e.kind];
    const vote = e.vote.favorite === "wrong" ? " A wrong answer is the favorite here, so with enough votes it always wins."
      : e.top_is_wrong ? " It is also the most common answer." : "";
    out.push(["Top mistake", clip(worst.text, 22), `${worst.count} of ${plural(e.wrong, "wrong answer")}. ${verdict}${vote}`]);
  }
  const vote = e?.vote.curve.at(-1);
  if (vote?.votes > 1) {
    out.push([`Vote of ${vote.votes}`, percent(vote.value), `Right this often if you asked ${vote.votes} times and kept the most common answer. One answer is right `
      + `${percent(e.vote.curve[0].value)} of the time. ${LEVEL} interval ${range(vote.ci)}.`, vote]);
  }
  if (top && !(e?.top_is_wrong && e.wrong_answers[0].key === top.key)) {
    const tied = top.tied > 1 ? ` Tied with ${top.tied - 1} more.` : "";
    out.push([e ? "Top answer" : `Said ${clip(top.text, 16)}`, e ? clip(top.text, 18) : percent(top.share), `${top.count} of ${f.n}, ${percent(top.share)}. ${LEVEL} interval ${range(top.ci)}.${tied}`, top]);
  }
  if (agreement) {
    out.push(["Two match", percent(agreement.value), `Chance that two different responses give the same answer. ${LEVEL} interval ${range(agreement.ci)}.`, agreement]);
  }
  if (effective && !e) {
    const [lo, hi] = effective.ci;
    const missing = f.n > f.answered ? " Each response without an answer counts as one more kind of answer." : "";
    out.push(["Effective answers", effective.value === null ? `over ${decimal(lo)}` : decimal(effective.value),
      `As varied as this many equally likely answers. Interval ${decimal(lo)} to ${hi ? decimal(hi) : "no upper limit"}.${missing}`]);
  }
  if (!e) {
    const next = distinct.next_is_known === null ? "" : ` The next answer has about a ${percent(distinct.next_is_known)} chance of being one of these.`;
    out.push(["Distinct answers", distinct.seen, `${distinct.once} seen only once.${next}`]);
  }
  if (f.target) {
    out.push([f.target.text, percent(f.target.share), `${f.target.count} of ${f.n}. You named this answer. Interval ${range(f.target.ci)}, valid if you chose it before seeing the data.`, f.target]);
  }
  if (f.n > f.answered) {
    const effect = e ? "Not counted as wrong." : top ? `If all of them agreed with the top answer, its share would be ${percent(top.share_if_missing_agree)}.` : "";
    out.push(["No answer", f.n - f.answered, `${reasons(f.missing)}. ${effect}`]);
  }
  return out;
}

function answers(g, f) {
  const wrong = wrongAnswers(g);
  const list = state.allAnswers ? f.answers : f.answers.slice(0, FIRST_ANSWERS);
  const longest = Math.max(1, f.answers[0]?.count ?? 0, ...Object.values(f.missing));
  const row = (key, sign, text, count, bar) => h("button", {
    class: "answer", "aria-pressed": String(!state.pattern && key === state.answer), "data-key": `answer-${key}`, title: text,
    onclick: () => select({ answer: key }),
  }, sign, h("span", { class: "text" }, clip(text, 120)), h("span", {}, bar(`width:${100 * count / longest}%`)), h("span", { class: "end" }, count));
  const sign = (key) => {
    if (!f.errors) return h("span");
    if (wrong.has(key) && wrong.get(key) < f.answers.find((a) => a.key === key).count) {
      return h("span", { class: "muted", "aria-label": "sometimes wrong", tip: `Judged wrong ${wrong.get(key)} times` }, "~");
    }
    return wrong.has(key) ? h("span", { class: "is-wrong", "aria-label": "wrong" }, "×") : h("span", { class: "is-right", "aria-label": "correct" }, "✓");
  };
  return h("div", {},
    h("h3", {}, "Answers"),
    list.map((a) => row(a.key, sign(a.key), a.text, a.count, (width) => h("span", { class: "length", style: `${width};display:flex` },
      shades(g, a, wrong).map((x) => h("i", { style: `flex:${x.count};background:${x.paint}` }))))),
    Object.entries(f.missing).map(([reason, n]) => row(NONE + reason, h("span"), `No answer: ${reason}`, n, (width) => h("span", { class: "length hatched", style: width }))),
    f.answers.length > list.length && h("button", { class: "button more", "data-key": "all-answers", onclick: () => { state.allAnswers = true; draw(); } }, `Show all ${f.answers.length} answers`));
}

function reading(g, f) {
  const all = responses(g);
  let list = all;
  let title = "All responses";
  const reason = state.answer?.startsWith(NONE) ? state.answer.slice(1) : null;
  if (state.pattern) {
    list = state.pattern.responses.map((i) => all[i]);
    title = `With “${state.pattern.text}”`;
  } else if (reason && f.missing[reason]) {
    list = all.filter((r) => r.answers[state.field].missing === reason);
    title = `No answer: ${reason}`;
  } else if (f.answers.some((a) => a.key === state.answer)) {
    list = all.filter((r) => r.answers[state.field].key === state.answer);
    title = `Answered “${clip(answerText(state.answer), 40)}”`;
  }
  return h("div", {},
    h("div", { class: "section-head" }, h("h3", {}, `${title}, ${list.length} of ${all.length}`),
      list !== all && h("button", { class: "button", "data-key": "all-responses", onclick: () => select({ answer: null }) }, "All responses")),
    h("div", { class: "reader", tabindex: "0", role: "region", "aria-label": title },
      list.slice(0, state.shown).map((r) => response(r, !!f.errors)),
      list.length > state.shown && h("button", { class: "button", onclick: () => { state.shown += 100; draw(); } }, `Show more, ${list.length - state.shown} left`)));
}

function response(r, judged) {
  const value = r.answers[state.field];
  const verdict = r.right === null ? null : r.right ? ["is-right", "correct"] : ["is-wrong", "wrong"];
  return h("article", { class: r === R.responses[state.picked] ? "response is-picked" : "response" },
    h("header", {}, h("span", {}, `#${r.index + 1}`), judged && verdict && h("span", { class: verdict[0] }, verdict[1]),
      h("span", {}, value.key === null ? `no answer: ${value.missing}` : clip(value.raw, 60))),
    h("p", {}, r.text ? highlighted(r.text, value.raw, judged) : h("em", { class: "muted" }, "(empty)")));
}

function highlighted(text, answer, last) {
  let start = -1;
  let size = 0;
  if (state.pattern) { // Its words may be split by punctuation or line breaks.
    const words = state.pattern.text.split(" ").map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/'/g, "['’]"));
    const match = text.match(new RegExp(`(?<![\\p{L}\\d])${words.join("[^\\p{L}\\d]+")}(?![\\p{L}\\d])`, "iu"));
    if (match) [start, size] = [match.index, match[0].length];
  } else if (answer) {
    [start, size] = [last ? text.lastIndexOf(answer) : text.indexOf(answer), answer.length];
  }
  if (start < 0 || size >= text.length) return text;
  return [text.slice(0, start), h("mark", {}, text.slice(start, start + size)), text.slice(start + size)];
}

function patterns() {
  const p = G[state.group].patterns;
  if (!p) return null;
  const compared = !p.too_few && p.found.some((x) => x.elsewhere !== null);
  const help = p.too_few ? null : "An exploratory search for openings, names, phrases and words that many responses share, leaving out the prompt's own. "
    + `One half of the responses proposed these. The other ${p.measured} measured them. The intervals hold together for all ${p.found.length} found, out of `
    + `${p.searched.toLocaleString("en")} candidates. Confirm a surprise with a new sample.`;
  const section = (...content) => h("section", { id: "patterns" }, titled("h2", "Wording that repeats", help), content);
  if (p.too_few) return section(h("p", { class: "muted" }, "Not searched. It takes at least 20 responses."));
  if (!p.found.length) return section(h("p", { class: "muted" }, "Nothing was shared by a tenth of the responses."));
  const lift = (x) => x.share - (x.elsewhere ?? 0);
  const sorted = [...p.found].sort((a, b) => lift(b) - lift(a));
  const list = state.allPatterns ? sorted : sorted.slice(0, FIRST_PATTERNS);
  return section(
    compared && h("div", { class: "key" }, swatch("--repeat", "This model"), h("span", {}, h("i", { class: "tick" }), "Other models, same prompt")),
    h("div", { class: "wording" }, list.map((x) => h("button", {
      "aria-pressed": String(state.pattern === x), "data-key": `pattern-${x.kind}-${x.text}`,
      tip: `${x.kind}, ${percent(x.share)}. Interval ${range(x.ci)}${x.elsewhere === null ? "" : `. Other models ${percent(x.elsewhere)}`}`,
      onclick: () => { select({ pattern: x }); document.getElementById("responses").scrollIntoView({ block: "start" }); },
    },
    h("span", { class: "text" }, x.text),
    h("span", { class: "length-of" }, h("i", { style: `width:${100 * x.share}%` }), x.elsewhere !== null && h("b", { style: `left:${100 * x.elsewhere}%` })),
    h("span", { class: "end" }, percent(x.share))))),
    sorted.length > list.length && h("button", { class: "button more", "data-key": "all-patterns", onclick: () => { state.allPatterns = true; draw(); } }, `Show all ${sorted.length}`));
}

function growth() {
  if (isJudged() || G.every((g) => g.n < 5)) return null;
  const [width, height, left, bottom, right] = [1100, 400, 44, 44, 230];
  const curve = (g) => field(g).distinct.curve;
  const x = d3.scaleLinear([0, d3.max(G, (g) => g.n)], [left, width - right]);
  const y = d3.scaleLinear([0, d3.max(G, (g) => field(g).distinct.seen) || 1], [height - bottom, 14]).nice(5);
  const svg = d3.create("svg").attr("viewBox", [0, 0, width, height]).attr("role", "img").attr("aria-label", "Distinct answers expected at each sample size");
  const whole = (scale) => scale.ticks(5).filter(Number.isInteger);
  svg.append("g").selectAll("line").data(whole(y)).join("line").attr("class", "grid").attr("x1", left).attr("x2", width - right).attr("y1", y).attr("y2", y);
  svg.append("g").selectAll("text").data(whole(y)).join("text").attr("x", left - 12).attr("y", (v) => y(v) + 4).attr("text-anchor", "end").text(String);
  svg.append("g").selectAll("text").data(whole(x)).join("text").attr("x", x).attr("y", height - bottom + 22).attr("text-anchor", "middle").text(String);
  svg.append("text").attr("x", (left + width - right) / 2).attr("y", height - 2).attr("text-anchor", "middle").text("responses");
  const line = d3.line(([n]) => x(n), ([, v]) => y(v));
  const lines = svg.append("g").selectAll("path").data(G.filter((g) => curve(g).length)).join("path").attr("class", "growth-line").attr("d", (g) => line(curve(g)));
  const mark = svg.append("circle").attr("r", 5).attr("class", "growth-mark");
  const name = svg.append("text").attr("class", "growth-name");
  const light = (g, [n, v] = curve(g).at(-1)) => {
    lines.classed("is-lit", (other) => other === g).filter((other) => other === g).raise();
    mark.attr("cx", x(n)).attr("cy", y(v));
    const [lastN, lastV] = curve(g).at(-1);
    name.attr("x", x(lastN) + 12).attr("y", y(lastV) + 4).text(clip(label(g), 32));
  };
  const rest = curve(G[state.group]).length ? G[state.group] : lines.data()[0];
  light(rest);
  const spots = lines.data().flatMap((g) => curve(g).map((point) => ({ g, point })));
  const finder = d3.Delaunay.from(spots, (s) => x(s.point[0]), (s) => y(s.point[1]));
  svg.on("pointermove", (event) => {
    const { g, point } = spots[finder.find(...d3.pointer(event))];
    light(g, point);
    showTip([h("strong", {}, `${decimal(point[1])} distinct`), h("span", { class: "tip-line" }, `in ${plural(point[0], "response")} · ${label(g)}`)], event.clientX, event.clientY);
  }).on("pointerleave", () => { light(rest); hideTip(); });
  return h("section", { id: "growth" },
    titled("h2", "New answers as the sample grows", "Average number of distinct answers in a random subset of each size. Compare groups at the same number of "
      + "responses, never by their totals. A curve still rising means the sample has not seen everything the group can say."),
    h("div", { class: "plot" }, svg.node()));
}

function comparisons() {
  const rows = R.comparisons.filter((c) => c.field === state.field);
  if (!rows.length) return null;
  const judged = rows.some((c) => c.error_rate);
  const change = (c) => number(c ? [h("strong", {}, points(c.difference)), ` (${points(c.ci[0])} to ${points(c.ci[1])})`, gap(c)] : "–");
  return h("section", { id: "comparisons" },
    titled("h2", "Differences between groups", `Second group minus first, in percentage points, with a ${LEVEL} interval for each line on its own. The last column `
      + `tests whether both groups answer alike, by permutation, adjusted for the ${rows.length} pairs in this table.`),
    table(["First", "Second", judged && "Error rate", "Share of the top answer", "Two responses match", "Match across groups", "Same distribution, adjusted p"].filter(Boolean),
      rows.map((c) => [
        h("td", {}, label(G[c.baseline])), h("td", {}, label(G[c.group])), judged && change(c.error_rate), change(c.top), change(c.agreement),
        number(percent(c.cross_agreement)), number(c.q < 0.001 ? "<0.001" : c.q.toFixed(3)),
      ].filter(Boolean))));
}

function explanations() {
  const items = [
    ["Share of the most common answer", "Count of the top answer over all responses, including those with no answer. The interval allows for the "
      + "winner having been picked after seeing the data. It misleads when the extraction merges different answers or splits equal ones."],
    ["Two responses match, and effective answers", "The first is the chance that two different responses agree. The second is one divided by it: 2.0 "
      + "means as varied as a fair coin. Both weigh common answers heavily and barely notice rare ones."],
    ["Distinct answers", "This number grows with every response collected. It is only comparable at the same sample size, which is what “Distinct in” shows."],
    ["Errors", "Wrong answers over judged answers. Refusals, empty or cut-off responses and unreadable formats are counted apart. Errors are mostly "
      + "the same when the interval for the most common one lies above half of all errors, and scattered when it lies below a fifth. Those cuts are "
      + "conventions. Unsettled means the data do not tell these apart. A repeated error can also be a mistake in the "
      + "answer key, or a question that can be read in two ways. Read it before blaming the model."],
    ["What the intervals assume", "Independent responses from one unchanging model. They say nothing about other prompts, other settings, or a later "
      + "version of the model. Picking the most striking of many groups is a choice they do not account for."],
  ];
  const comparing = { none: "exact text", number: "numbers", basic: "text, ignoring case and outer punctuation" };
  const read = R.fields.map((f) => `“${f.name}” read by ${f.kind}${f.spec ? ` ${f.spec}` : ""} and compared as ${comparing[f.normalize]}`);
  return h("section", { id: "reading" },
    h("h2", {}, "How to read this"),
    R.note && h("p", { class: "note" }, R.note),
    h("div", { style: "margin-top:20px" }, items.map(([title, text]) => h("details", {}, h("summary", {}, title), h("p", {}, text)))),
    h("p", { class: "meta", style: "margin-top:24px" }, `Made with ${R.tool}. ${read.join(". ")}.`));
}

/* Drawing */

function draw() {
  const focused = document.activeElement?.dataset?.key;
  const caret = document.activeElement?.selectionStart;
  const scroll = scrollY;
  document.getElementById("tip").hidden = true;
  const view = {
    overview, responses: detail, numbers: () => [byModel(), everyGroup(), comparisons(), growth()], method: explanations,
  }[state.view];
  document.getElementById("app").replaceChildren(heading(), ...[view()].flat(3).filter(Boolean));
  scrollTo(0, scroll);
  const picked = document.querySelector(".is-picked");
  if (picked) picked.parentNode.scrollTop = picked.offsetTop;
  if (focused) {
    const node = [...document.querySelectorAll("[data-key]")].find((n) => n.dataset.key === focused);
    node?.focus({ preventScroll: true });
    if (node?.type === "search") node.setSelectionRange(caret, caret);
  }
  document.getElementById("nav").replaceChildren(...Object.entries(VIEWS)
    .filter(([id]) => id !== "overview" || G.length > 1)
    .map(([id, text]) => h("a", { href: id === "responses" ? `#responses/${state.group}` : `#${id}`, "aria-current": id === state.view ? "page" : null }, text)));
}

function drawTheme() {
  const now = document.documentElement.dataset.theme || "auto";
  const pick = (theme) => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("rottenford-theme", theme); } catch { /* no storage */ }
    drawTheme();
    draw();
    picture?.repaint();
  };
  document.getElementById("theme").replaceChildren(...["auto", "light", "dark"].map((theme) => h("button", {
    "aria-pressed": String(theme === now), onclick: () => pick(theme),
  }, theme[0].toUpperCase() + theme.slice(1))));
}

function start() {
  const [best] = strongest(1);
  Object.assign(state, { group: best?.group ?? 0, answer: best?.answer.key ?? null, pattern: null, shown: FIRST_RESPONSES });
}

drawTheme();
start();
readAddress();
addEventListener("popstate", readAddress);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { draw(); picture?.repaint(); });
