"use strict";

const R = JSON.parse(document.getElementById("data").textContent);
const G = R.groups;
const LEVEL = `${+(100 * R.level).toFixed(2)}%`;
const FIRST_ROWS = 40;
const FIRST_ANSWERS = 14;
const FIRST_RESPONSES = 20;
const MOST_FINDINGS = 5;

const manyPrompts = new Set(G.map((g) => g.prompt)).size > 1;
const manyModels = new Set(G.map((g) => g.model)).size > 1;

const state = {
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

/* Actions */

function select(changes, target) {
  Object.assign(state, { pattern: null, shown: FIRST_RESPONSES }, changes);
  draw();
  if (target) document.getElementById(target).scrollIntoView({ block: "start" });
}

function selectGroup(index, answer) {
  const top = field(G[index]).answers[0]?.key ?? null;
  const judged = field(G[index]).errors;
  const next = answer ?? (judged ? judged.wrong_answers[0]?.key ?? top : top);
  select({ group: index, answer: next, allAnswers: false }, "responses");
}

/* Sections */

function heading() {
  return h("div", {},
    h("h1", {}, R.title),
    h("p", { class: "meta" }, `${plural(R.responses.length, "response")} in ${plural(G.length, "group")}. `
      + "A group is one prompt sent to one model many times."),
    R.note && h("p", { class: "note" }, R.note));
}

function findings() {
  const list = strongest(MOST_FINDINGS);
  if (!list.length || G.length === 1) return null;
  const judged = isJudged();
  return h("section", { id: "findings" },
    h("h2", {}, judged ? "Errors that repeat most" : "Answers that repeat most"),
    h("p", { class: "lead" }, judged
      ? "One wrong answer per problem, counted in every model that got the same question. If two models share it, the cause may be the question."
      : "The answer each prompt brings back most, counted in every model that got the same prompt."),
    h("div", { class: "key" },
      swatch("--repeat", "This answer"),
      judged ? [swatch("--repeat-soft", "Other wrong answers"), swatch("--right", "Correct")] : swatch("--rest", "Other answers")),
    list.map((x) => finding(x, judged)));
}

function finding({ group, answer }, judged) {
  const g = G[group];
  const expect = field(g).errors?.expect ?? [];
  const others = G.map((o, i) => [o, i, (judged ? field(o).errors?.wrong_answers ?? [] : field(o).answers).find((a) => a.key === answer.key)?.count ?? 0])
    .filter(([o]) => o.prompt === g.prompt)
    .sort((a, b) => b[2] / field(b[0]).n - a[2] / field(a[0]).n);
  return h("article", { class: "finding" },
    h("div", {},
      h("h3", {}, manyPrompts ? g.prompt : clip(answer.text, 60)),
      g.text && h("p", { class: "asked" }, clip(g.text, 320)),
      h("p", { class: "said" }, "Answered ", h("strong", {}, clip(answer.text, 60)),
        expect.length > 0 && [". Answer key: ", h("strong", {}, clip(expect.join(" or "), 60))], ".")),
    h("div", {}, others.slice(0, 8).map(([o, i, count]) => h("button", {
      class: "count", "data-key": `finding-${i}-${answer.key}`, onclick: () => selectGroup(i, answer.key),
    },
    h("span", {}, manyModels ? o.model : o.prompt),
    split(field(o), answer.key, count, judged),
    h("span", { class: "end" }, h("strong", {}, count), ` of ${field(o).n}`)))));
}

function split(f, key, count, judged) {
  const wrong = judged ? f.errors?.wrong ?? 0 : 0;
  const right = judged ? f.errors?.right ?? 0 : 0;
  const parts = [["--repeat", count], ["--repeat-soft", wrong - count], ["--right", right], ["--rest", judged ? 0 : f.answered - count]];
  return h("span", { class: "bar", "aria-hidden": "true" },
    parts.filter(([, n]) => n > 0).map(([paint, n]) => h("i", { style: `flex:${n};background:var(${paint})` })),
    f.n > f.answered && h("i", { class: "hatched", style: `flex:${f.n - f.answered}` }));
}

const swatch = (paint, text) => h("span", {}, h("i", { style: `background:var(${paint})` }), text);

function models() {
  const rows = R.overall.filter((o) => o.field === state.field);
  if (!rows.length || !isJudged()) return null;
  const estimate = (x) => number(x ? [h("strong", {}, percent(x.value)), ` (${range(x.ci)})`] : "–");
  return h("section", { id: "models" },
    h("h2", {}, "By model"),
    h("p", { class: "lead" }, "Means over prompts, every prompt weighing the same. The first interval is about these prompts "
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

function overview() {
  const judged = isJudged();
  const size = field(G[0]).distinct.at_common_size.m;
  let rows = G.map((g, i) => [g, i]).filter(([g]) => label(g).toLowerCase().includes(state.find.toLowerCase()));
  const by = (value) => rows.sort(([a], [b]) => value(b) - value(a));
  if (state.order === "share") by((g) => field(g).top?.share ?? -1);
  if (state.order === "error") by((g) => errorRate(g)?.value ?? -1);
  const total = rows.length;
  if (!state.allRows) rows = rows.slice(0, FIRST_ROWS);
  return h("section", { id: "groups" },
    h("div", { class: "section-head" }, h("h2", {}, G.length === 1 ? "The answers" : "Every group"), overviewTools(judged)),
    h("p", { class: "lead" }, "Each bar holds all the responses of a group, and each block is one distinct answer. "
      + "A wide block is an answer that kept coming back. Select a row to read its responses."),
    h("div", { class: "key" },
      judged ? [swatch("--right", "Correct"), swatch("--repeat", "Wrong, one block per distinct answer")]
        : [state.answer !== null && !state.answer.startsWith(NONE) && swatch("--repeat", clip(answerText(state.answer), 50)),
          swatch("--rest", "Other answers")],
      G.some((g) => field(g).n > field(g).answered) && h("span", {}, h("i", { class: "hatched" }), "No answer")),
    h("div", { class: "grid head" },
      h("span", {}, "Group"), h("span", {}, "Responses"),
      h("span", {}, judged ? `Error rate, ${LEVEL} interval` : `Most common answer, ${LEVEL} interval`),
      judged ? h("span", {}, "Errors") : h("span", { class: "end" }, "Effective answers"),
      h("span", { class: "end" }, judged ? "Most common" : `Distinct in ${size}`),
      h("span", { class: "end" }, "No answer")),
    rows.map(([g, i]) => overviewRow(g, i, judged, size)),
    total > rows.length && h("button", { class: "button more", onclick: () => select({ allRows: true }) }, `Show all ${total} groups`));
}

function overviewTools(judged) {
  const orders = [["file", "Original order"], ["share", "Most repeated first"], judged && ["error", "Highest error rate first"]];
  return h("div", { class: "tools" },
    R.fields.length > 1 && h("div", { class: "segmented", role: "group", "aria-label": "What to compare" }, R.fields.map((f) => h("button", {
      "aria-pressed": String(f.name === state.field),
      "data-key": `field-${f.name}`,
      onclick: () => { state.field = f.name; start(); draw(); },
    }, f.name))),
    G.length > 8 && h("input", {
      type: "search", placeholder: "Find a group", "aria-label": "Find a group", "data-key": "find", value: state.find,
      oninput: (event) => { state.find = event.target.value; draw(); },
    }),
    G.length > 1 && h("select", {
      "aria-label": "Order", "data-key": "order", onchange: (event) => { state.order = event.target.value; draw(); },
    }, orders.filter(Boolean).map(([value, text]) => h("option", { value, selected: value === state.order ? "" : null }, text))));
}

function overviewRow(g, i, judged, size) {
  const f = field(g);
  const e = f.errors;
  const rate = errorRate(g);
  let estimate = h("span", { class: "muted" }, e ? "None could be judged" : judged ? "Not judged" : "No answers");
  if (e ? rate : !judged && f.top) {
    const { value, ci } = e ? rate : { value: f.top.share, ci: f.top.ci };
    estimate = [
      h("span", { class: "estimate" }, !e && `${clip(f.top.text, 16)} `, h("strong", {}, percent(value)),
        h("span", { class: "muted" }, `  ${range(ci)}`)),
      whisker(value, ci),
    ];
  }
  const effective = f.effective && (f.effective.value === null ? `over ${decimal(f.effective.ci[0])}` : decimal(f.effective.value));
  return h("button", {
    class: "row grid", "aria-current": String(i === state.group), "data-key": `group-${i}`, onclick: () => selectGroup(i),
  },
  h("span", {}, h("span", { class: "name" }, manyPrompts ? g.prompt : g.model), manyPrompts && manyModels && h("span", { class: "model" }, g.model)),
  distribution(g),
  h("span", {}, estimate),
  judged ? h("span", { class: "kind" }, e ? KINDS[e.kind] : "") : h("span", { class: "end", "data-label": "Effective answers" }, effective),
  judged ? h("span", { class: "end", "data-label": "Most common" }, f.top ? clip(f.top.text, 12) : "")
    : h("span", { class: "end", "data-label": `Distinct in ${size}` }, decimal(f.distinct.at_common_size.expected ?? 0)),
  h("span", { class: "end", "data-label": "No answer" }, f.n - f.answered || "0"));
}

/* A habit is one wide block. Scattered answers are slivers. */
function distribution(g) {
  const f = field(g);
  const wrong = wrongAnswers(g);
  const list = f.answers.flatMap((a) => shades(g, a, wrong));
  if (f.errors) list.sort((a, b) => (a.paint === REPEAT) - (b.paint === REPEAT));
  const bar = h("span", { class: "bar", "aria-hidden": "true" });
  let rare = 0;
  let rareAnswers = 0;
  for (const a of list) {
    if (a.count / f.n < 0.006 && a.key !== state.answer && a.paint !== RIGHT) {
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

function detail() {
  const g = G[state.group];
  const f = field(g);
  const e = f.errors;
  const reader = R.fields.find((x) => x.name === state.field).by_model;
  return h("section", { id: "responses" },
    h("h2", {}, label(g)),
    g.text && h("p", { class: "prompt" }, g.text),
    h("p", { class: "meta" }, conditions(g)),
    e && e.expect.length > 0 && h("p", { class: "meta" }, `Accepted answer: ${e.expect.join(" or ")}.`),
    reader && h("p", { class: "meta" }, `“${state.field}” was read from each response by the model ${reader}. Its mistakes count here as answers.`),
    g.notes.length > 0 && h("ul", { class: "warnings" }, g.notes.map((n) => h("li", {}, n))),
    h("dl", { class: "facts" }, facts(f).map(([name, value, why]) => h("div", {},
      h("dt", {}, name), h("dd", { class: "value" }, value), h("dd", { class: "why" }, why)))),
    h("div", { class: "columns" }, answers(g, f), reading(g, f)));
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
    out.push(["Wrong answers", percent(e.rate.value), `${e.wrong} of ${e.wrong + e.right} judged. ${LEVEL} interval ${range(e.rate.ci)}.`]);
  }
  if (e?.wrong) {
    const [worst] = e.wrong_answers;
    const verdict = {
      systematic: "Most errors are this same one.",
      recurring: "Some errors keep coming back, and none is the majority.",
      scattered: "No single error makes up a fifth of them.",
      unsettled: `It makes up ${range(e.dominant.ci)} of all errors, which leaves the kind of error open.`,
    }[e.kind];
    out.push(["Most repeated error", clip(worst.text, 22), `${worst.count} of ${plural(e.wrong, "wrong answer")}. ${verdict}`]);
  }
  if (top) {
    const tied = top.tied > 1 ? ` Tied with ${top.tied - 1} more.` : "";
    const vote = e?.top_is_wrong ? " It is wrong, so picking the most common answer here would fail." : "";
    out.push(["Most common answer", clip(top.text, 26), `${top.count} of ${f.n}, ${percent(top.share)}. ${LEVEL} interval ${range(top.ci)}.${tied}${vote}`]);
  }
  if (agreement) {
    out.push(["Two responses match", percent(agreement.value), `Chance that two different responses give the same answer. ${LEVEL} interval ${range(agreement.ci)}.`]);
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
    out.push([f.target.text, percent(f.target.share), `${f.target.count} of ${f.n}. You named this answer. Interval ${range(f.target.ci)}, valid if you chose it before seeing the data.`]);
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
    h("div", { class: "section-head" }, h("h3", {}, "Answers")),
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
      list !== all && h("button", { class: "button", "data-key": "all-responses", onclick: () => select({ answer: null }) }, "Show all")),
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
  const g = G[state.group];
  const p = g.patterns;
  if (!p) return null;
  const section = (...content) => h("section", { id: "patterns" }, h("h2", {}, "Wording that repeats"), content);
  if (p.too_few) return section(h("p", { class: "lead" }, "Not searched. It takes at least 20 responses."));
  const compared = p.found.some((x) => x.elsewhere !== null);
  const lift = (x) => x.share - (x.elsewhere ?? 0);
  return section(
    h("p", { class: "lead" }, `${label(g)}. An exploratory search for openings, names, phrases and words that many responses share, `
      + `leaving out the prompt's own. One half of the responses proposed these patterns. The other ${p.measured} measured them. `
      + `The intervals hold together for all ${p.found.length} listed, out of ${p.searched.toLocaleString("en")} candidates. `
      + `${compared ? "What sets this group apart from the other models comes first. " : ""}Treat a surprise as a question for a new sample.`),
    p.found.length === 0 ? h("p", {}, "Nothing was shared by a tenth of the responses.")
      : table(["Wording", "Type", "Share of responses", "Interval", compared && "Other models, same prompt"].filter(Boolean),
        [...p.found].sort((a, b) => lift(b) - lift(a)).map((x) => [
          h("td", {}, h("button", {
            "aria-pressed": String(state.pattern === x), "data-key": `pattern-${x.kind}-${x.text}`,
            onclick: () => { select({ pattern: x }); document.querySelector(".columns").scrollIntoView({ block: "start" }); },
          }, x.text)),
          h("td", {}, x.kind),
          number(h("span", { class: "share" }, h("span", {}, h("i", { style: `width:${100 * x.share}%` })), percent(x.share))),
          number(range(x.ci)),
          compared && number(x.elsewhere === null ? "–" : percent(x.elsewhere)),
        ].filter(Boolean))));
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
    h("h2", {}, "Distinct answers grow with the sample"),
    h("p", { class: "lead" }, "Average number of distinct answers in a random subset of each size. Compare groups at the same number of "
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
    h("h2", {}, "Comparisons"),
    h("p", { class: "lead" }, `Second group minus first, in percentage points, with a ${LEVEL} interval for each line on its own. The last column `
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
    h("div", { style: "margin-top:20px" }, items.map(([title, text]) => h("details", {}, h("summary", {}, title), h("p", {}, text)))),
    h("p", { class: "meta", style: "margin-top:24px" }, `Made with ${R.tool}. ${read.join(". ")}.`));
}

/* Drawing */

function draw() {
  const focused = document.activeElement?.dataset?.key;
  const caret = document.activeElement?.selectionStart;
  const scroll = scrollY;
  document.getElementById("app").replaceChildren(...[
    heading(), findings(), models(), overview(), detail(), patterns(), growth(), comparisons(), explanations(),
  ].filter(Boolean));
  scrollTo(0, scroll);
  if (focused) {
    const node = [...document.querySelectorAll("[data-key]")].find((n) => n.dataset.key === focused);
    node?.focus({ preventScroll: true });
    if (node?.type === "search") node.setSelectionRange(caret, caret);
  }
  const names = { findings: "Findings", groups: "Groups", responses: "Responses", patterns: "Patterns", comparisons: "Comparisons", reading: "Method" };
  document.getElementById("nav").replaceChildren(...Object.entries(names)
    .filter(([id]) => document.getElementById(id))
    .map(([id, text]) => h("a", { href: `#${id}` }, text)));
}

function drawTheme() {
  const now = document.documentElement.dataset.theme || "auto";
  const pick = (theme) => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("ruttenford-theme", theme); } catch { /* no storage */ }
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
draw();
