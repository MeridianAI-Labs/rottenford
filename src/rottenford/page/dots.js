"use strict";

/* Every response as one dot. Equal answers pack into one disc, so a mistake that repeats is a mass and mistakes that
   never repeat are dust. Drawn on a canvas because a study has thousands of responses. The labels are real buttons,
   and the bars and tables further down hold the same numbers for whoever cannot use the picture. */

const MOST_DOTS = 12000;
const TURN = Math.PI * (3 - Math.sqrt(5)); // The angle between seeds in a sunflower: it fills a disc evenly at any count.
const DOT = 0.74; // Radius of a dot when the spiral has unit spacing. Neighbors stay apart.
const WIDEST = 7.5; // Pixels. Few responses should not turn into balloons.
const STILL = matchMedia("(prefers-reduced-motion: reduce)");

const KIND_PAINT = { right: "--right", repeat: "--repeat", other: "--repeat-soft", rest: "--rest", none: "--none" };

const discRadius = (n) => (n === 1 ? 0.95 : Math.sqrt(n - 0.5) + 0.85);
const seed = (i) => [Math.sqrt(i + 0.5) * Math.cos(i * TURN), Math.sqrt(i + 0.5) * Math.sin(i * TURN)];

/* The responses of some groups as dots. Beyond MOST_DOTS, each dot stands for several responses with the same answer or
   a neighboring one, picked at regular steps, which keeps the proportions. */
function toDots(indices, name) {
  const total = d3.sum(indices, (i) => G[i].fields[name].n);
  const step = Math.ceil(total / MOST_DOTS);
  const [dots, every] = [[], []];
  for (const i of indices) {
    const f = G[i].fields[name];
    const rank = new Map(f.answers.map((a, k) => [a.key, k]));
    const top = f.errors ? f.errors.wrong_answers[0] : f.answers[0];
    const repeated = top?.count > 1 ? top.key : null;
    const [from, to] = G[i].responses;
    const all = d3.range(from, to).map((id) => {
      const { key } = R.responses[id].answers[name];
      const { right } = R.responses[id];
      const again = key !== null && key === repeated;
      const kind = key === null ? "none" : !f.errors ? (again ? "repeat" : "rest") : right === null ? "rest" : right ? "right" : again ? "repeat" : "other";
      return { id, group: i, key, kind };
    });
    all.sort((a, b) => (rank.get(a.key) ?? Infinity) - (rank.get(b.key) ?? Infinity) || a.id - b.id);
    for (const [k, d] of all.entries()) {
      every.push(d);
      if (k % step === 0) dots.push(d);
    }
  }
  return { dots, step, every };
}

/* One group: a disc per answer, the discs packed around the largest. No answer is not an answer in common, so those stay loose. */
function cluster(dots) {
  const parts = [...d3.group(dots.filter((d) => d.key !== null), (d) => d.key).values()];
  const discs = [...parts, ...dots.filter((d) => d.key === null).map((d) => [d])].map((members) => ({ members, r: discRadius(members.length) + 0.5 }));
  d3.packSiblings(discs);
  const ring = d3.packEnclose(discs) ?? { x: 0, y: 0, r: 1 };
  const spots = new Map();
  for (const { members, x, y } of discs) {
    members.forEach((d, i) => {
      const [dx, dy] = members.length === 1 ? [0, 0] : seed(i);
      spots.set(d, [x + dx - ring.x, y + dy - ring.y]);
    });
  }
  return { spots, r: ring.r };
}

/* Where everything goes. A layout is { height, size, at: Map(dot, [x, y]), labels }. */

function clustersLayout(dots, width, { panels, cell, foot, head }) {
  const packed = new Map(d3.group(dots, (d) => d.group));
  for (const [i, members] of packed) packed.set(i, cluster(members));
  const gap = 56;
  const across = width >= 860 ? panels.length : 1;
  const wide = (width - gap * (across - 1)) / across;
  const most = d3.max(panels, (p) => p.groups.length);
  const fit = Math.max(2, Math.floor(wide / cell));
  // One column more or less, if that leaves fewer holes in the last row. A phone has no room to give.
  const columns = most <= fit ? Math.max(1, most) : wide < 500 ? fit : d3.least([fit, Math.max(2, fit - 1), fit + 1], (c) => (c - (most % c)) % c);
  const side = wide / columns;
  const scale = Math.min(WIDEST / DOT, d3.min(packed.values(), (c) => (side / 2 - 5) / c.r));
  const at = new Map();
  const labels = [];
  const tallest = (row) => 2 * scale * (d3.max(row, (i) => packed.get(i)?.r ?? 0) ?? 0) + 10;
  const rowOf = (panel, r) => panel.groups.slice(r, r + columns);
  let [bottom, top] = [0, 0];
  panels.forEach((panel, p) => {
    if (across === 1) top = bottom + (p ? 40 : 0);
    const left = across === 1 ? 0 : p * (wide + gap);
    if (panel.model) labels.push({ type: "head", x: left, y: top, width: wide, model: panel.model });
    let y = top + (panel.model ? head : 0);
    for (let r = 0; r < panel.groups.length; r += columns) {
      const row = rowOf(panel, r);
      const tall = across === 1 ? tallest(row) : d3.max(panels, (other) => tallest(rowOf(other, r)));
      row.forEach((i, c) => {
        const x = left + (c + 0.5) * side;
        for (const [d, [dx, dy]] of packed.get(i)?.spots ?? []) at.set(d, [x + scale * dx, y + tall / 2 + scale * dy]);
        labels.push({ type: "cell", x: x - side / 2, y: y + tall, width: side, group: i });
      });
      y += tall + foot;
    }
    bottom = Math.max(bottom, y);
  });
  return { height: bottom, size: scale * DOT, at, labels };
}

/* The same dots in rows, one row per kind of answer: lengths that can be compared. */
function rowsLayout(dots, width, { panels, rows, head }) {
  const gap = 56;
  const across = width >= 860 ? panels.length : 1;
  const wide = (width - gap * (across - 1)) / across;
  const binned = panels.map((panel) => {
    const mine = new Set(panel.groups);
    return rows.map((row) => d3.sort(dots.filter((d) => mine.has(d.group) && row.has(d)), (d) => d.kind !== "repeat"));
  });
  const longest = d3.max(binned.flat(), (b) => b.length) || 1;
  let deep = 4;
  while (deep < 16 && wide / Math.ceil(longest / deep) < 7) deep += 1;
  const pitch = Math.min(11, wide / Math.ceil(longest / deep));
  const at = new Map();
  const labels = [];
  let [bottom, top] = [0, 0];
  panels.forEach((panel, p) => {
    if (across === 1) top = bottom;
    const left = across === 1 ? 0 : p * (wide + gap);
    if (panel.model) labels.push({ type: "head", x: left, y: top, width: wide, model: panel.model });
    let y = top + (panel.model ? head : 0);
    rows.forEach((row, r) => {
      labels.push({ type: "row", x: left, y, width: wide, text: row.text, share: row.share(panel.groups) });
      binned[p][r].forEach((d, k) => at.set(d, [left + (Math.floor(k / deep) + 0.5) * pitch, y + 28 + ((k % deep) + 0.5) * pitch]));
      y += 28 + deep * pitch + 18;
    });
    bottom = Math.max(bottom, y);
  });
  return { height: bottom, size: pitch * 0.41, at, labels };
}

function paintDots(context, dots, places, size, lit) {
  const style = getComputedStyle(document.documentElement);
  for (const [kind, members] of d3.group(dots, (d) => d.kind)) {
    const paint = style.getPropertyValue(KIND_PAINT[kind]).trim();
    for (const on of [false, true]) {
      context.beginPath();
      const r = kind === "none" ? size - 0.6 : size;
      for (const d of members) {
        if (lit(d) !== on) continue;
        const [x, y] = places(d);
        context.moveTo(x + r, y);
        context.arc(x, y, Math.max(0.4, r), 0, 7);
      }
      context.globalAlpha = on ? 1 : 0.22;
      if (kind === "none") {
        context.strokeStyle = paint;
        context.lineWidth = 1.1;
        context.stroke();
      } else {
        context.fillStyle = paint;
        context.fill();
      }
    }
  }
  context.globalAlpha = 1;
}

/* A living picture of some dots.
   layout(width) places them, drawLabel turns a label into a node, same(a, b) says which dots light up together. */
function dotPicture({ dots, layout, drawLabel, describe, same, onpick, entrance }) {
  const canvas = h("canvas", { "aria-hidden": "true" });
  const overlay = h("div", { class: "dot-labels" });
  const node = h("div", { class: "dots" }, canvas, overlay);
  const context = canvas.getContext("2d");
  const reach = d3.randomLcg(0.42);
  const from = new Map();
  const wait = new Map(dots.map((d) => [d, reach()]));
  let [now, width, height, size, clock, finder] = [null, 0, 0, 0, null, null];
  let [hovered, filter] = [null, null];
  const here = new Map();

  const lit = (d) => (hovered ? same(hovered, d) : filter ? filter(d) : true);

  function paint() {
    const ratio = devicePixelRatio || 1;
    const [w, t] = [Math.round(width * ratio), Math.round(height * ratio)];
    if (canvas.width !== w || canvas.height !== t) [canvas.width, canvas.height] = [w, t];
    node.style.height = `${height}px`;
    canvas.style.height = `${height}px`;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    paintDots(context, dots, (d) => here.get(d), size, lit);
    if (hovered) {
      const [x, y] = here.get(hovered);
      context.beginPath();
      context.arc(x, y, size + 2.5, 0, 7);
      context.lineWidth = 2;
      context.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--ink");
      context.stroke();
    }
  }

  function settle() {
    clock?.stop();
    clock = null;
    for (const d of dots) here.set(d, now.at.get(d));
    [height, size] = [now.height, now.size];
    finder = d3.Delaunay.from(dots, (d) => here.get(d)[0], (d) => here.get(d)[1]);
    overlay.classList.remove("is-moving");
    paint();
  }

  function arrange(moving, duration = 1000) {
    if (!width) return;
    now = layout(width);
    overlay.replaceChildren(...now.labels.map((l) => {
      const label = drawLabel(l);
      label.style.cssText += `;left:${l.x}px;top:${l.y}px;width:${l.width}px`;
      return label;
    }));
    hovered = null;
    if (!moving || STILL.matches) return settle();
    const [tall, big] = [height, size];
    for (const d of dots) from.set(d, here.get(d));
    overlay.classList.add("is-moving");
    clock?.stop();
    finder = null;
    clock = d3.timer((elapsed) => {
      const whole = d3.easeCubicInOut(Math.min(1, elapsed / duration));
      height = tall + (now.height - tall) * whole;
      size = big + (now.size - big) * whole;
      for (const d of dots) {
        const t = d3.easeCubicInOut(Math.max(0, Math.min(1, (elapsed - 500 * wait.get(d)) / duration)));
        const [[x0, y0], [x1, y1]] = [from.get(d), now.at.get(d)];
        here.set(d, [x0 + (x1 - x0) * t, y0 + (y1 - y0) * t]);
      }
      if (elapsed >= duration + 500) settle();
      else paint();
    });
  }

  const nearest = (event) => {
    if (!finder || !dots.length) return null;
    const box = canvas.getBoundingClientRect();
    const [x, y] = [event.clientX - box.left, event.clientY - box.top];
    const d = dots[finder.find(x, y)];
    const [dx, dy] = here.get(d);
    return Math.hypot(dx - x, dy - y) <= Math.max(12, size + 5) ? d : null;
  };
  const hover = (d) => {
    if (d === hovered) return;
    hovered = d;
    canvas.style.cursor = d ? "pointer" : "";
    paint();
  };
  canvas.addEventListener("pointermove", (event) => {
    hover(nearest(event));
    if (hovered) showTip(describe(hovered), event.clientX, event.clientY);
    else hideTip();
  });
  canvas.addEventListener("pointerleave", () => { if (now) hover(null); hideTip(); });
  canvas.addEventListener("click", (event) => { const d = nearest(event); if (d) onpick(d); });

  new ResizeObserver(([{ contentRect }]) => {
    if (!contentRect.width || Math.abs(contentRect.width - width) < 1) return;
    const first = !width;
    width = contentRect.width;
    if (first && entrance && !STILL.matches) { // Each answer arrives on its own, then finds the ones equal to it.
      now = layout(width);
      [height, size] = [now.height, now.size * 0.8];
      for (const d of dots) here.set(d, [reach() * width, reach() * height]);
      arrange(true, 1500);
    } else arrange(false);
  }).observe(node);

  return {
    node,
    repaint: () => { if (width && !clock) paint(); },
    rearrange: () => arrange(true),
    show: (test) => { filter = test; if (width && !clock) paint(); },
  };
}
