"use strict";

const R = JSON.parse(document.getElementById("data").textContent);
const G = R.groups;
const LEVEL = `${+(100 * R.level).toFixed(2)}%`;
const FIRST_ROWS = 24;
const FIRST_ANSWERS = 12;
const FIRST_RESPONSES = 20;
const FIRST_PATTERNS = 10;
const MOST_FINDINGS = 7;
const VIEWS = { overview: "Overview", responses: "Responses", numbers: "All numbers", method: "Method" };

const manyPrompts = new Set(G.map((g) => g.prompt)).size > 1;
const manyModels = new Set(G.map((g) => g.model)).size > 1;

const state = {
  view: "overview",
  prompt: null, // The prompt in the table of answers by model.
  allPatterns: false,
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

function tooltip(node, text) {
  const tip = document.getElementById("tip");
  node.addEventListener("pointermove", (event) => {
    tip.textContent = typeof text === "function" ? text(event) : text;
    tip.hidden = !tip.textContent;
    tip.style.left = `${Math.min(event.clientX + 14, innerWidth - tip.offsetWidth - 8)}px`;
    tip.style.top = `${event.clientY + 40 > innerHeight ? event.clientY - 40 : event.clientY + 18}px`;
  });
  node.addEventListener("pointerleave", () => { tip.hidden = true; });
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
   Dividing by n + 4 keeps a handful of matching responses from outranking a large sample. */
function strongest(limit) {
  const found = new Map();
  const judged = isJudged();
  G.forEach((g, i) => {
    const f = field(g);
    if (judged && !f.errors) return;
    const top = f.errors ? f.errors.wrong_answers[0] : f.answers[0];
    if (!top || top.count < 2) return;
    const score = top.count / (f.n + 4);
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
  Object.assign(state, { pattern: null, shown: FIRST_RESPONSES }, changes);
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
  return isJudged() ? [modelTiles(), h("div", { class: "pair" }, failures(), mistakes()), groups()]
    : [habitTiles(), answersByModel(), groups()];
}

/* One tile per model: how often it is wrong, and whether the wrong answers are one mistake or many. */
function modelTiles() {
  const names = [...new Set(G.map((g) => g.model))];
  const tiles = names.map((name) => {
    const mine = G.filter((g) => g.model === name && field(g).errors);
    const rate = R.overall.find((o) => o.model === name && o.field === state.field)?.error_rate ?? (mine.length === 1 ? errorRate(mine[0]) : null);
    if (!mine.length) return null;
    const sum = (value) => mine.reduce((total, g) => total + value(field(g)), 0);
    const repeated = sum((f) => (f.errors.wrong_answers[0]?.count > 1 ? f.errors.wrong_answers[0].count : 0));
    return h("div", { class: "tile" },
      h("h2", {}, name),
      h("p", { class: "big" }, rate ? percent(rate.value) : "–", h("span", {}, "wrong")),
      rate && h("div", { tip: `${LEVEL} interval ${range(rate.ci)}${mine.length > 1 ? `, mean of ${mine.length} prompts` : ""}` }, whisker(rate.value, rate.ci)),
      stack([
        ["--right", sum((f) => f.errors.right), "correct"],
        ["--repeat", repeated, "the most repeated mistake of each prompt"],
        ["--repeat-soft", sum((f) => f.errors.wrong) - repeated, "other mistakes"],
        ["hatched", sum((f) => f.n - f.answered), "no answer"],
      ]));
  });
  return h("section", { id: "models" },
    h("div", { class: "tiles" }, tiles),
    h("div", { class: "key" }, swatch("--right", "Correct"), swatch("--repeat", "Same mistake again"), swatch("--repeat-soft", "Other mistakes"),
      G.some((g) => field(g).n > field(g).answered) && h("span", {}, h("i", { class: "hatched" }), "No answer")));
}

function stack(parts) {
  const total = parts.reduce((sum, [, n]) => sum + n, 0);
  return h("span", { class: "bar" }, parts.filter(([, n]) => n > 0).map(([paint, n, what]) => h("i", {
    class: paint === "hatched" ? paint : null,
    style: `flex:${n}${paint === "hatched" ? "" : `;background:var(${paint})`}`,
    tip: `${n.toLocaleString("en")} of ${total.toLocaleString("en")}: ${what}`,
  })));
}

/* Without an answer key: the strongest habits. */
function habitTiles() {
  const seen = new Set();
  const list = strongest(Infinity).filter(({ answer }) => !seen.has(answer.key) && seen.add(answer.key)).slice(0, 3);
  return h("section", { id: "habits" }, h("div", { class: "tiles" }, list.map(({ group, answer }) => {
    const { top } = field(G[group]);
    return h("button", { class: "tile", "data-key": `habit-${group}`, onclick: () => selectGroup(group, answer.key) },
      h("h2", {}, clip(answer.text, 40)),
      h("p", { class: "big" }, percent(top.share), h("span", {}, `of ${field(G[group]).n}`)),
      h("div", { tip: `${LEVEL} interval ${range(top.ci)}` }, whisker(top.share, top.ci)),
      h("p", { class: "meta" }, label(G[group])));
  })));
}

/* Each group by how often it is wrong and how much of that is a single mistake. */
function failures() {
  const enough = 5;
  const judged = G.map((g, i) => ({ g, i, e: field(g).errors })).filter((x) => x.e?.rate);
  const points = judged.filter((x) => x.e.wrong >= enough).map((x) => ({ ...x, x: 100 * x.e.rate.value, y: 100 * x.e.dominant.share }));
  const names = [...new Set(judged.map((x) => x.g.model))];
  const shape = (model) => (names.length > 1 && names.length <= 4 ? `dot shape-${names.indexOf(model)}` : "dot shape-0");
  const labels = place(points);
  return h("section", { id: "failures" },
    titled("h2", "One mistake, or many?", "Each point is a prompt and a model. Further right, it is wrong more often. Higher up, more of its wrong "
      + `answers are the same one. Groups with fewer than ${enough} errors are left out, because their height would be luck.`),
    points.length === 0 ? h("p", { class: "muted" }, `No group has ${enough} errors.`) : h("div", { class: "scatter" },
      h("span", { class: "axis-top" }, "↑ Always the same mistake"),
      h("div", { class: "field" },
        [25, 50, 75].map((v) => [h("i", { class: "across", style: `bottom:${v}%` }), h("i", { class: "up", style: `left:${v}%` })]),
        points.map((p) => h("button", {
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

function mistakes() {
  const list = strongest(MOST_FINDINGS);
  return h("section", { id: "findings" },
    titled("h2", "Mistakes that repeat most", "The wrong answer each prompt brings back most, in the model that gave it most. If several models share it, "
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
          style: `background:color-mix(in srgb, var(--repeat) ${Math.round(100 * value)}%, var(--soft));${value > 0.8 ? "color:var(--bg)" : ""}`,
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
  const estimate = (x) => number(x ? [h("strong", {}, percent(x.value)), ` (${range(x.ci)})`] : "–");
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
  const estimate = (x, text) => number(x ? [text && `${clip(text, 16)} `, h("strong", {}, percent(x.value ?? x.share)), ` (${range(x.ci)})`] : "–");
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
  return h("span", { class: "whisker", style: "display:block", "aria-hidden": "true" },
    h("b", { style: `left:${100 * lo}%;width:${100 * (hi - lo)}%` }), h("u", { style: `left:${100 * value}%` }));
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
        h("dl", { class: "stats" }, facts(f).map(([name, value, why, estimate]) => h("div", {},
          h("dt", {}, name, hint(why)), h("dd", {}, value), estimate && h("dd", {}, whisker(estimate.value ?? estimate.share, estimate.ci))))),
        answers(g, f)),
      reading(g, f)),
    patterns(),
  ];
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
    const vote = e.top_is_wrong ? " It is also the most common answer, so a majority vote would be wrong." : "";
    out.push(["Top mistake", clip(worst.text, 22), `${worst.count} of ${plural(e.wrong, "wrong answer")}. ${verdict}${vote}`]);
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
  return h("article", { class: "response" },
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
  const [width, height, left, bottom, right] = [940, 320, 40, 36, 190];
  const mostResponses = Math.max(...G.map((g) => g.n));
  const mostAnswers = Math.max(1, ...G.map((g) => field(g).distinct.seen));
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((s) => mostAnswers / s <= 5) ?? Math.ceil(mostAnswers / 5);
  const ceiling = Math.ceil(mostAnswers / step) * step;
  const x = (n) => left + (width - left - right) * n / mostResponses;
  const y = (v) => height - bottom - (height - bottom - 12) * v / ceiling;
  const svg = (tag, props, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(props)) node.setAttribute(name, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const plot = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Distinct answers expected at each sample size" });
  for (let v = 0; v <= ceiling; v += step) {
    plot.append(svg("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), stroke: "var(--line)" }));
    plot.append(svg("text", { x: left - 10, y: y(v) + 4, "text-anchor": "end" }, v));
  }
  for (let i = 0; i <= 4; i += 1) {
    const n = Math.round(mostResponses * i / 4);
    plot.append(svg("text", { x: x(n), y: height - bottom + 20, "text-anchor": "middle" }, n));
  }
  plot.append(svg("text", { x: x(mostResponses / 2), y: height, "text-anchor": "middle" }, "responses"));
  const line = (g, stroke) => svg("path", {
    d: `M${field(g).distinct.curve.map(([n, v]) => `${x(n).toFixed(1)} ${y(v).toFixed(1)}`).join("L")}`,
    fill: "none", stroke, "stroke-width": 2, "stroke-linejoin": "round",
  });
  const chosen = G[state.group];
  for (const g of G) if (g !== chosen) plot.append(line(g, "var(--rest)"));
  plot.append(line(chosen, "var(--repeat)"));
  const [n, v] = field(chosen).distinct.curve.at(-1) ?? [0, 0];
  plot.append(svg("circle", { cx: x(n), cy: y(v), r: 5, fill: "var(--repeat)", stroke: "var(--bg)", "stroke-width": 2 }));
  plot.append(svg("text", { x: x(n) + 12, y: y(v) + 4, style: "fill:var(--ink);font-weight:600" }, clip(label(chosen), 28)));
  tooltip(plot, (event) => nearestPoint(event, plot, { x, y, width, height }));
  return h("section", { id: "growth" },
    titled("h2", "New answers as the sample grows", "Average number of distinct answers in a random subset of each size. Compare groups at the same number of "
      + "responses, never by their totals. A curve still rising means the sample has not seen everything the group can say."),
    h("div", { class: "plot" }, plot));
}

function nearestPoint(event, plot, { x, y, width, height }) {
  const box = plot.getBoundingClientRect();
  const [px, py] = [(event.clientX - box.left) * width / box.width, (event.clientY - box.top) * height / box.height];
  let best = { distance: 40, text: "" };
  for (const g of G) {
    for (const [n, v] of field(g).distinct.curve) {
      const distance = Math.hypot(x(n) - px, y(v) - py);
      if (distance < best.distance) best = { distance, text: `${label(g)}: ${decimal(v)} distinct in ${n}` };
    }
  }
  return best.text;
}

function comparisons() {
  const rows = R.comparisons.filter((c) => c.field === state.field);
  if (!rows.length) return null;
  const judged = rows.some((c) => c.error_rate);
  const change = (c) => number(c ? [h("strong", {}, points(c.difference)), ` (${points(c.ci[0])} to ${points(c.ci[1])})`] : "–");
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
