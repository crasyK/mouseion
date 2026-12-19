// Mouseion site: draws every harness from site/data/<id>.json in the diagram grammar of
// tools/site/SKILL.md and shows the data behind each part on click. No build step, no dependencies.
'use strict';

const COL = { ink: '#121212', mute: '#5b6266', rule: '#c9d5db', slate: '#2e6f8e', amber: '#b87500',
  amberPale: '#f8efdc', mem: '#e9f4ed', memInk: '#3f7d5a', white: '#ffffff' };
const CAPI = { 'read': 'eye', 'shell / code exec': 'terminal', 'edit': 'pencil', 'write / create': 'file',
  'search files': 'search', 'web': 'globe', 'skills': 'book', 'subagents': 'people', 'ask the user': 'comment',
  'plans / todos / goals': 'tasklist', 'other': 'dot-fill', 'scheduling / background': 'clock',
  'tool search / MCP': 'plug', 'finish': 'check-circle', 'memory': 'database' };
const FI = { squeeze: 'archive', inject: 'pin', remind: 'bell', rerender: 'sync', repair: 'tools', guard: 'shield',
  reask: 'redo', loop: 'iterations', limit: 'hourglass', fallback: 'arrow-switch', trim: 'filter', annotate: 'tag',
  finish: 'goal', spawn: 'repo-forked' };
const JUNCTIONS = {
  in: ['In', 'Before each request: session_start, user_prompt, pre_request. Drawn as the ring around the model.'],
  reply: ['Reply', 'After the model answers: post_response. Drawn as the triangle on the call arrow.'],
  call: ['Call', 'Before a tool runs: pre_check, pre_tool. Drawn as the ring around the tool box.'],
  result: ['Result', 'After a tool ran: post_tool. Drawn as the triangle on the return arrow.'],
  end: ['End', 'When the model stops: stop. Solid bar: it can keep the model going; dotted: it acts without blocking; grey: nothing.'],
};
const NUMBER_LABELS = { system_prompt_chars: 'System prompt (chars)', tools: 'Tools', tool_schema_bytes: 'Tool schemas (bytes)',
  first_request_bytes: 'First request (bytes)', largest_request_bytes: 'Largest request (bytes)',
  requests_per_task: 'Requests per task', fausth_lines: 'Fausth lines', runner_lines: 'Runner lines',
  recordings: 'Recordings', token_identical: 'Token-identical replays' };

let ICONS = {}, INDEX = null, FAMILIES = {}, DOC = null, UNITS = [];
const NS = 'http://www.w3.org/2000/svg';

// ---------- svg primitives
function el(tag, attrs, parent) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== undefined && v !== null) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
}
const tw = (s, size, bold) => s.length * size * (bold ? 0.6 : 0.55);
// break text into at most `max` lines of width `maxW`; the last line ends in … when it doesn't fit
function wrapText(s, size, bold, maxW, max) {
  const clip = l => { if (tw(l, size, bold) <= maxW) return l; while (l.length > 1 && tw(l + '…', size, bold) > maxW) l = l.slice(0, -1); return l + '…'; };
  const lines = []; let cur = '';
  for (const w of String(s || '').split(/\s+/).filter(Boolean)) {
    const t = cur ? cur + ' ' + w : w;
    if (!cur || tw(t, size, bold) <= maxW) cur = t; else { lines.push(cur); cur = w; }
  }
  if (cur) lines.push(cur);
  if (lines.length > max) {
    const kept = lines.slice(0, max); let l = kept[max - 1];
    while (l.length > 1 && tw(l + '…', size, bold) > maxW) l = l.slice(0, -1);
    kept[max - 1] = l + '…'; return kept.map(clip);
  }
  return lines.map(clip);
}
const LH = 17; // title line height; a title block of n lines is 9 + 17n high (26 for one line)
function titleLines(p, lines, x, y0, data, opts) {
  opts = opts || {};
  lines.forEach((l, i) => { const t = p.text(l, x, y0 + 18 + i * LH, opts.size || 14, opts.color || COL.ink, opts.weight || 600, opts.anchor ? { 'text-anchor': opts.anchor } : {}); if (data) hit(t, data); });
}
class P { // a painter that tracks its bounds
  constructor(g) { this.g = g; this.x0 = 1e9; this.y0 = 1e9; this.x1 = -1e9; this.y1 = -1e9; }
  grow(x, y, w, h) { this.x0 = Math.min(this.x0, x); this.y0 = Math.min(this.y0, y); this.x1 = Math.max(this.x1, x + w); this.y1 = Math.max(this.y1, y + h); }
  rect(x, y, w, h, r, fill, stroke, sw, extra) { this.grow(x, y, w, h); return el('rect', { x, y, width: w, height: h, rx: r, fill: fill || 'none', stroke: stroke || 'none', 'stroke-width': sw || 0, ...extra }, this.g); }
  path(d, box, attrs) { if (box) this.grow(...box); return el('path', { d, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', ...attrs }, this.g); }
  icon(name, size, color, x, y, extra) {
    this.grow(x, y, size, size);
    const g = el('g', { transform: `translate(${x},${y}) scale(${size / 24})`, fill: color, ...extra }, this.g);
    g.innerHTML = ICONS[name] || ICONS['dot-fill'] || '';
    return g;
  }
  text(s, x, y, size, color, weight, extra) { this.grow(x, y - size, tw(s, size, weight >= 600), size * 1.3); const t = el('text', { x, y, 'font-size': size, fill: color, 'font-weight': weight || 400, ...extra }, this.g); t.textContent = s; return t; }
}
function hit(node, data) { node.classList.add('hit'); node.dataset.hit = JSON.stringify(data); return node; }

function badge(p, icon, label, cx, cy, data) {
  const w = 6 + 12 + 4 + tw(label, 11, true) + 8, h = 19;
  const g = el('g', {}, p.g); const q = new P(g);
  q.rect(cx - w / 2 - 2, cy - h / 2 - 2, w + 4, h + 4, 12, COL.white);
  q.rect(cx - w / 2, cy - h / 2, w, h, 9.5, COL.slate);
  q.icon(icon, 12, COL.white, cx - w / 2 + 6, cy - 6);
  q.text(label, cx - w / 2 + 22, cy + 4, 11, COL.white, 600);
  p.grow(q.x0, q.y0, q.x1 - q.x0, q.y1 - q.y0);
  if (data) hit(g, data);
  return w;
}
// a chip's look: stacked when the family has more than one entry at that junction; status live (default),
// unproven (claimed, no proof: white, dashed), stale (proof no longer holds: faded), off (not running: grey, struck)
function chipLook(data) {
  const u = data && data.u != null ? UNITS[data.u] : null;
  if (!u || !data.f) return {};
  const n = ((u.J || {})[data.j] || {})[data.f] || 1;
  return { stack: n > 1, status: (((u.status || {})[data.j]) || {})[data.f] || 'live' };
}
function chip(p, fam, x, y, data) {
  const g = el('g', {}, p.g); const q = new P(g);
  const { stack, status } = chipLook(data);
  const S = { live: [COL.amberPale, COL.amber, COL.amber, null], unproven: [COL.white, COL.amber, COL.amber, '3 3'],
    stale: [COL.amberPale, COL.rule, '#c9a66b', null], off: [COL.white, COL.rule, COL.rule, null] }[status || 'live'] || [];
  if (stack) q.rect(x + 3, y - 3, 24, 24, 12, S[0], S[1], 1.5, S[3] ? { 'stroke-dasharray': S[3] } : {});
  q.rect(x, y, 24, 24, 12, S[0], S[1], 1.5, S[3] ? { 'stroke-dasharray': S[3] } : {});
  q.icon(FI[fam] || 'dot-fill', 14, S[2], x + 5, y + 5);
  if (status === 'off') q.path(`M${x + 5} ${y + 19} L${x + 19} ${y + 5}`, null, { stroke: COL.mute, 'stroke-width': 1.5 });
  p.grow(x, y - (stack ? 3 : 0), 24 + (stack ? 3 : 0), 24 + (stack ? 3 : 0));
  hit(g, data);
}
function grid(p, list, cols, x0, yNear, dir, mk) {
  // a stacked chip is 3 wider (its back disc peeks out right): the next chip moves along, so every gap stays 4
  let x = x0;
  list.forEach((f, i) => { const r = Math.floor(i / cols), d = mk(f); if (i % cols === 0) x = x0;
    chip(p, f, x, dir < 0 ? yNear - 24 - r * 28 : yNear + r * 28, d); x += 28 + (chipLook(d).stack ? 3 : 0); });
}
const famsOf = (u, j) => Object.entries((u.J || {})[j] || {}).sort((a, b) => b[1] - a[1]).map(e => e[0]);
const hasJ = (u, j) => famsOf(u, j).some(f => (((u.status || {})[j]) || {})[f] !== 'off'); // a junction whose hooks are all off draws grey

function endDisc(p, cx, standalone, uid) {
  if (standalone) {
    el('circle', { cx, cy: 0, r: 14, fill: COL.ink }, p.g); p.grow(cx - 14, -14, 28, 28);
    p.rect(cx - 5, -5, 10, 10, 2, COL.white);
  } else {
    el('circle', { cx, cy: 0, r: 15, fill: COL.white }, p.g); p.grow(cx - 15, -15, 30, 30);
    p.icon('play', 28, COL.ink, cx - 14, -14);
  }
}
function stopBar(p, x, u, uid) {
  const s = u.stop || 'none'; const col = s === 'none' ? COL.rule : COL.amber;
  const g = el('g', {}, p.g);
  const dash = s === 'non' ? '0.1 7' : null;
  el('path', { d: `M${x} -18 L${x} 18`, stroke: COL.white, 'stroke-width': 8, 'stroke-dasharray': dash, 'stroke-linecap': 'round' }, g);
  el('path', { d: `M${x} -18 L${x} 18`, stroke: col, 'stroke-width': 4, 'stroke-dasharray': dash, 'stroke-linecap': 'round' }, g);
  el('rect', { x: x - 8, y: -22, width: 16, height: 44, fill: 'transparent' }, g);
  p.grow(x - 4, -18, 8, 36);
  hit(g, { u: uid, part: 'junction', j: 'end' });
}
function marker(p, d, on, data) {
  const g = el('g', {}, p.g);
  el('path', { d, fill: on ? COL.amber : COL.rule, stroke: COL.white, 'stroke-width': 4, 'paint-order': 'stroke', 'stroke-linejoin': 'round' }, g);
  hit(g, data);
}
function modelPill(p, uid) {
  const g = el('g', {}, p.g); const q = new P(g);
  q.rect(20, -32, 130, 64, 32, COL.ink);
  const w = 26 + tw('model', 16, true); const x0 = 85 - w / 2;
  q.icon('cpu', 18, COL.white, x0, -9); q.text('model', x0 + 26, 6, 16, COL.white, 600);
  p.grow(20, -32, 130, 64); hit(g, { u: uid, part: 'model' });
}
function inRing(p, u, uid) {
  const on = hasJ(u, 'in');
  p.rect(12, -40, 146, 80, 40, 'none', on ? COL.amber : COL.rule, on ? 3 : 1.2, on ? {} : { 'stroke-dasharray': '4 4' });
  hit(p.rect(12, -40, 146, 80, 40, 'none', 'transparent', 12), { u: uid, part: 'junction', j: 'in' });
  grid(p, famsOf(u, 'in'), 4, 28, -48, -1, f => ({ u: uid, part: 'junction', j: 'in', f }));
}

// ---------- the agent (final design) and the model call
function drawAgent(p, u, uid, standalone, discX) {
  const J = j => ({ u: uid, part: 'junction', j });
  inRing(p, u, uid); modelPill(p, uid);
  const icons = (u.caps || []).map(c => CAPI[c] || 'dot-fill');
  const n = Math.max(1, icons.length), cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const mx = 300, mw = 16 + cols * 28, mh = 16 + rows * 28, my = -mh / 2;
  const callOn = hasJ(u, 'call');
  p.rect(mx - 8, my - 8, mw + 16, mh + 16, 22, 'none', callOn ? COL.amber : COL.rule, callOn ? 3 : 1.2, callOn ? {} : { 'stroke-dasharray': '4 4' });
  hit(p.rect(mx - 8, my - 8, mw + 16, mh + 16, 22, 'none', 'transparent', 10), J('call'));
  const box = el('g', {}, p.g); const bq = new P(box);
  bq.rect(mx, my, mw, mh, 16, COL.white, COL.ink, 2);
  icons.forEach((ic, i) => bq.icon(ic, 18, COL.ink, mx + 12 + (i % cols) * 28, my + 12 + Math.floor(i / cols) * 28));
  p.grow(mx, my, mw, mh); hit(box, { u: uid, part: 'tools' });
  const fc = famsOf(u, 'call');
  grid(p, fc, cols, mx + 9 + Math.floor((cols - Math.min(cols, fc.length)) / 2) * 28, my - 14, -1, f => ({ ...J('call'), f }));
  const x1 = 168, x2 = 282, mid = 225;
  p.path(`M${x1} -14 L${x2} -14 L${x2 - 11} -21`, [x1, -21, x2 - x1, 7], { stroke: COL.ink, 'stroke-width': 2 });
  p.path(`M${x2} 14 L${x1} 14 L${x1 + 11} 21`, [x1, 14, x2 - x1, 7], { stroke: COL.ink, 'stroke-width': 2 });
  marker(p, `M${mid - 8} -23 L${mid + 8} -14 L${mid - 8} -5 Z`, hasJ(u, 'reply'), J('reply'));
  marker(p, `M${mid + 8} 5 L${mid - 8} 14 L${mid + 8} 23 Z`, hasJ(u, 'result'), J('result'));
  const left = (cx, cols, n) => cx - (Math.min(cols, n) * 28 - 4) / 2;
  const fr = famsOf(u, 'reply'), fs = famsOf(u, 'result');
  grid(p, fr, 3, left(mid, 3, fr.length), -29, -1, f => ({ ...J('reply'), f }));
  grid(p, fs, 3, left(mid, 3, fs.length), 29, 1, f => ({ ...J('result'), f }));
  if (u.cap) badge(p, 'history', String(u.cap), 200, 0, { u: uid, part: 'limits' });
  const labels = [['log', u.prompt, 'model'], ['code', u.schema, 'tools']].filter(b => b[1]);
  const widths = labels.map(b => 6 + 12 + 4 + tw(b[1], 11, true) + 8); const tot = widths.reduce((a, b) => a + b, 0) + 6 * (labels.length - 1);
  let bx = 85 - tot / 2; labels.forEach((b, i) => { badge(p, b[0], b[1], bx + widths[i] / 2, 38, { u: uid, part: b[2] }); bx += widths[i] + 6; });
  badge(p, 'apps', String(u.tools || 0), mx + mw, my + mh + 6, { u: uid, part: 'tools' });
  const xr = mx + mw + 8, dx = discX ?? xr + 78;
  p.path(`M${xr} 0 L${dx - 14} 0`, [xr, -1, dx - 14 - xr, 2], { stroke: COL.ink, 'stroke-width': 2 });
  stopBar(p, xr + 32, u, uid);
  grid(p, famsOf(u, 'end'), 1, xr + 20, -26, -1, f => ({ ...J('end'), f }));
  endDisc(p, dx, standalone, uid);
  return { disc: dx, mcx: mx + mw / 2, mtop: my - 8, resultX: mid, barX: xr + 32, ringLeft: 12 };
}
function drawCall(p, u, uid, standalone, discX) {
  const J = j => ({ u: uid, part: 'junction', j });
  inRing(p, u, uid); modelPill(p, uid);
  if (u.prompt) badge(p, 'log', u.prompt, 85, 38, { u: uid, part: 'model' });
  const xs = 158, fr = famsOf(u, 'reply');
  const gl = xs + 34, gw = Math.max(1, Math.min(3, fr.length)) * 28 - 4, tx = gl + gw / 2;   // chip grid clear of the ring
  const bar = gl + gw + 18, disc = discX ?? bar + 46;
  p.path(`M${xs} 0 L${disc} 0`, [xs, -1, disc - xs, 2], { stroke: COL.ink, 'stroke-width': 2 });
  marker(p, `M${tx - 8} -9 L${tx + 8} 0 L${tx - 8} 9 Z`, hasJ(u, 'reply'), J('reply'));
  grid(p, fr, 3, gl, -15, -1, f => ({ ...J('reply'), f }));
  stopBar(p, bar, u, uid);
  grid(p, famsOf(u, 'end'), 1, bar - 12, -44, -1, f => ({ ...J('end'), f }));
  endDisc(p, disc, standalone, uid);
  return { disc, mcx: 85, mtop: -40, resultX: tx, barX: bar, ringLeft: 12 };
}

// ---------- layout: every function returns {w, h, ay, outX, draw(parent, x, y)}
const register = u => { UNITS.push(u); return UNITS.length - 1; };

function layoutCurated(u, uid) {
  const tmp = el('svg', { style: 'position:absolute;left:-99999px;top:0;visibility:hidden' }); document.body.appendChild(tmp);
  const tg = el('g', {}, tmp); const r = drawCurated(tg, u, uid, false); const bb = tg.getBBox(); tmp.remove();
  const pad = 24, cardX = bb.x - pad, cardY = bb.y - pad, disc = Math.max(r.ox + r.a.disc, bb.x + bb.width + pad);
  const cardW = disc - cardX, cardH = bb.height + 2 * pad;
  const lines = u.title ? wrapText(u.title, 14, true, Math.max(160, cardW), 2) : [], titleH = lines.length ? 9 + LH * lines.length : 0;
  return { w: cardW, h: titleH + cardH, ay: titleH - cardY + r.oy, outX: cardW + 15, mcx: r.ox + r.a.mcx - cardX, cardTop: titleH, kind: 'unit', u,
    draw(parent, x, y) {
      const g = el('g', { transform: `translate(${x},${y})` }, parent);
      if (lines.length) titleLines(new P(g), lines, 0, 0, { u: uid, part: 'model' });
      const card = el('g', { transform: `translate(${-cardX},${titleH - cardY})` }, g);
      el('rect', { x: cardX, y: cardY, width: cardW, height: cardH, rx: 18, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, card);
      drawCurated(card, u, uid, false, disc - r.ox);
    } };
}
function layoutUnit(u, opts) {
  opts = opts || {};
  const uid = register(u);
  if (u.curators && !opts.stack) return layoutCurated(u, uid);
  const probe = el('g'); const p = new P(probe);
  const kind = u.kind === 'agent' ? drawAgent : drawCall;
  const a = kind(p, u, uid, false);
  const pad = 20;
  const cardX = p.x0 - pad, cardY = p.y0 - pad, cardW = a.disc - cardX, cardH = p.y1 - p.y0 + 2 * pad;
  const lines = u.title ? wrapText(u.title, 14, true, Math.max(160, cardW - (opts.stack ? 40 : 0)), 2) : [];
  const subs = u.does ? wrapText(u.does + (u.cosmetic ? ' · never reaches the agent' : ''), 12, false, Math.max(160, cardW - (opts.stack ? 40 : 0)), 2) : []; // what this call does here
  const titleH = lines.length ? 9 + LH * lines.length + 15 * subs.length + (subs.length ? 2 : 0) + (opts.stack ? 12 : 0) : 0;
  return { w: cardW, h: titleH + cardH, ay: titleH - cardY, outX: cardW + 15, mcx: a.mcx - cardX, cardTop: titleH, kind: 'unit', u,
    draw(parent, x, y) {
      const g = el('g', { transform: `translate(${x},${y})` }, parent);
      if (lines.length) titleLines(new P(g), lines, 0, 0, { u: uid, part: 'model' });
      subs.forEach((l, i) => hit(new P(g).text(l, 0, LH * lines.length + 14 + 15 * i, 12, COL.mute, 400), { u: uid, part: 'model' }));
      const card = el('g', { transform: `translate(${-cardX},${titleH - cardY})` }, g);
      if (opts.stack) { el('rect', { x: cardX + 12, y: cardY - 12, width: cardW, height: cardH, rx: 18, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, card); el('rect', { x: cardX + 6, y: cardY - 6, width: cardW, height: cardH, rx: 18, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, card); }
      el('rect', { x: cardX, y: cardY, width: cardW, height: cardH, rx: 18, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, card);
      kind(new P(card), u, uid, false);
      if (opts.stack) { const q = new P(g); badge(q, 'stack', '×' + opts.stack, cardW + 2, titleH - 12); }
    } };
}
// a code card: the title is measured and wraps to two lines; a wide title lengthens the out line
function layoutCode(node) {
  const title = node.title || '';
  const lines = title ? wrapText(title, 14, true, 180, 2) : [];
  const titleH = lines.length ? 9 + LH * lines.length : 0;
  const w = Math.max(70, Math.ceil(Math.max(0, ...lines.map(l => tw(l, 14, true))))), outX = w + 10;
  const data = { part: 'code', title, note: node.note, proof: node.proof };
  return { w, h: titleH + 64, ay: titleH + 32, outX, kind: 'code', title, titleH,
    draw(parent, x, y) {
      const g = el('g', { transform: `translate(${x},${y})` }, parent);
      titleLines(new P(g), lines, 0, 0, data);
      const c = el('g', { transform: `translate(0,${titleH})` }, g); const q = new P(c);
      hit(q.rect(0, 0, 70, 64, 14, COL.white, COL.rule, 1.5), data);
      q.rect(12, 12, 40, 40, 10, COL.white, COL.ink, 2); q.icon('code', 18, COL.ink, 23, 23);
      q.path('M52 32 L62 32', null, { stroke: COL.ink, 'stroke-width': 1.5 });
      if (outX > 80) q.path(`M80 32 L${outX} 32`, null, { stroke: COL.ink, 'stroke-width': 1.5 });
      el('circle', { cx: 70, cy: 32, r: 10, fill: COL.white }, c); q.icon('play', 18, COL.ink, 61, 23);
    } };
}
// gates sit on the flow line: a person must act (diamond), the program waits (circle), something leaves (dark box)
const GATES = { person: ['person', 'A person must act here: approve, answer, merge.'],
  wait: ['clock', 'The program waits here: a timer, a queue, an outside event.'],
  write: ['upload', 'An outward write: something leaves the system (a post, a push, a message, a file others read).'] };
function layoutGate(node) {
  const kind = GATES[node.gate] ? node.gate : 'person';
  const lines = node.title ? wrapText(node.title, 14, true, 150, 2) : [];
  const titleH = lines.length ? 9 + LH * lines.length : 0;
  const w = Math.ceil(Math.max(44, ...lines.map(l => tw(l, 14, true)))), cx = w / 2, ay = titleH + 22;
  const data = { part: 'gate', gate: kind, title: node.title, note: node.note, proof: node.proof };
  return { w, h: ay + 22, ay, outX: w, inX: cx - 21, kind: 'gate', title: node.title,
    draw(parent, X, Y) {
      const g = el('g', { transform: `translate(${X},${Y})` }, parent); const p = new P(g);
      lines.forEach((l, i) => p.text(l, cx, 18 + i * LH, 14, COL.ink, 600, { 'text-anchor': 'middle' }));
      if (cx + 20 < w) p.path(`M${cx + 20} ${ay} L${w} ${ay}`, null, { stroke: COL.ink, 'stroke-width': 1.5 });
      const sh = el('g', {}, g); const q = new P(sh);
      if (kind === 'person') q.path(`M${cx} ${ay - 21} L${cx + 21} ${ay} L${cx} ${ay + 21} L${cx - 21} ${ay} Z`, null, { fill: COL.white, stroke: COL.ink, 'stroke-width': 2 });
      else if (kind === 'wait') el('circle', { cx, cy: ay, r: 18, fill: COL.white, stroke: COL.ink, 'stroke-width': 2 }, sh);
      else q.rect(cx - 18, ay - 16, 36, 32, 9, COL.ink);
      q.icon(GATES[kind][0], 16, kind === 'write' ? COL.white : COL.ink, cx - 8, ay - 8);
      hit(sh, data);
    } };
}
// a pointer to another map or stage (dashed blue pill); in an atlas it opens that map
function layoutRef(node) {
  const label = String(node.ref), w = Math.ceil(36 + tw(label, 13, true) + 14), h = 32;
  const data = { part: 'ref', title: label, to: node.to, note: node.note };
  return { w, h, ay: h / 2, outX: w, kind: 'ref', title: label,
    draw(parent, X, Y) {
      const g = el('g', {}, parent); const q = new P(g);
      q.rect(X, Y, w, h, 16, COL.white, COL.slate, 1.5, { 'stroke-dasharray': '5 3' });
      q.icon('arrow-right', 16, COL.slate, X + 12, Y + 8); q.text(label, X + 36, Y + 21, 13, COL.slate, 600);
      hit(g, data);
    } };
}
// a catalogue block: many like items (state files, lessons, checks) in one card, the first few shown
const STATUS = { live: [COL.ink, COL.ink, 'live'], unproven: [COL.white, COL.amber, 'unproven'], stale: ['#c9a66b', '#c9a66b', 'stale'], off: [COL.white, COL.rule, 'off'] };
function layoutList(node) {
  const items = (node.items || []).map(it => typeof it === 'string' ? { title: it } : it);
  const show = Math.min(items.length, node.show || 5), more = items.length - show, W = node.width || 280, rowH = 19, head = 40;
  const label = wrapText(node.list, 13, true, W - 100, 1)[0] || '';
  const rows = items.slice(0, show).map(it => wrapText(it.title, 12, false, W - 44, 1)[0] || '');
  const h = head + show * rowH + (more ? rowH : 0) + 8;
  const data = { part: 'list', title: node.list, items, note: node.note };
  return { w: W, h, ay: 20, outX: W, kind: 'list', title: node.list,
    draw(parent, X, Y) {
      const g = el('g', {}, parent); const q = new P(g);
      q.rect(X, Y, W, h, 14, COL.white, COL.rule, 1.5);
      q.icon(node.icon && ICONS[node.icon] ? node.icon : 'list-unordered', 16, COL.ink, X + 12, Y + 12);
      q.text(label, X + 36, Y + 25, 13, COL.ink, 600);
      const bw = 6 + 12 + 4 + tw(String(items.length), 11, true) + 8; badge(q, 'rows', String(items.length), X + W - 12 - bw / 2, Y + 20);
      q.path(`M${X + 12} ${Y + head - 2} L${X + W - 12} ${Y + head - 2}`, null, { stroke: '#e9e7e1', 'stroke-width': 1 });
      rows.forEach((r, i) => { const yy = Y + head + i * rowH + 13, s = STATUS[items[i].status] || STATUS.live;
        el('circle', { cx: X + 19, cy: yy - 4, r: 3.5, fill: s[0], stroke: s[1], 'stroke-width': 1.5 }, g); q.text(r, X + 30, yy, 12, COL.ink, 400); });
      if (more) q.text(`+ ${more} more`, X + 30, Y + head + show * rowH + 13, 12, COL.mute, 400);
      hit(g, data);
    } };
}
// a plain frame around part of a program (no lineage hosted: that is the membrane's job)
function layoutSection(node) {
  const b = layout(node.body), pad = 22, top = 38, bw = Math.max(b.w, b.outX);
  const w = pad * 2 + bw, h = top + b.h + pad, ay = top + b.ay, oy = top + (b.oy ?? b.ay);
  const L = { w, h, ay, oy, outX: w, inX: pad + (b.inX || 0), kind: 'section', title: node.section, body: b,
    draw(parent, X, Y) {
      const g = el('g', {}, parent);
      hit(el('rect', { x: X, y: Y, width: w, height: h, rx: 18, fill: 'transparent', stroke: '#b3b0a6', 'stroke-width': 1.2, 'stroke-dasharray': '6 5' }, g), { part: 'section', title: node.section, note: node.note });
      const t = el('text', { x: X + 18, y: Y + 24, 'font-size': 11, 'font-weight': 600, fill: COL.mute, 'letter-spacing': '0.08em' }, g); t.textContent = String(node.section).toUpperCase();
      b.draw(g, X + pad, Y + top);
      if (!L.bare && pad + b.outX < w) arrow(g, [[X + pad + b.outX, Y + oy], [X + w, Y + oy]], { nohead: true });
    } };
  return L;
}
// a catalogue grid: blocks side by side in rows of `cols`, no flow between them
function layoutGrid(node) {
  const kids = node.grid.map(layout), cols = node.cols || 3, G = 28;
  // blocks in a grid carry no flow: sections there drop their out line, and so does a seq's last step
  kids.forEach(k => { k.bare = true; if (k.body) k.body.bare = true; });
  const cw = [], rh = [];
  kids.forEach((k, i) => { const c = i % cols, r = Math.floor(i / cols); cw[c] = Math.max(cw[c] || 0, Math.max(k.w, k.outX)); rh[r] = Math.max(rh[r] || 0, k.h); });
  const xs = cw.map((_, c) => cw.slice(0, c).reduce((a, b) => a + b + G, 0)), ys = rh.map((_, r) => rh.slice(0, r).reduce((a, b) => a + b + G, 0));
  const w = xs[xs.length - 1] + cw[cw.length - 1], h = ys[ys.length - 1] + rh[rh.length - 1];
  return { w, h, ay: kids[0].ay, outX: w, kind: 'grid',
    draw(parent, X, Y) { kids.forEach((k, i) => k.draw(parent, X + xs[i % cols], Y + ys[Math.floor(i / cols)])); } };
}
function drawStore(parent, x, y, s) {
  const g = el('g', {}, parent); const q = new P(g);
  q.path(`M${x} ${y + 6} a20 6 0 0 0 40 0 a20 6 0 0 0 -40 0 v24 a20 6 0 0 0 40 0 v-24`, null, { fill: COL.white, stroke: COL.slate, 'stroke-width': 2 });
  q.text(s.lab, x + 48, y + 23, 12, COL.slate, 600);
  hit(g, { part: 'store', title: s.title, note: s.note, reads: s.reads, writes: s.writes, proof: s.proof });
}
function arrow(parent, pts, o) {
  o = o || {};
  const [ax, ay] = pts[pts.length - 2], [bx, by] = pts[pts.length - 1];
  const L = Math.hypot(bx - ax, by - ay) || 1, dx = (bx - ax) / L, dy = (by - ay) / L;
  let d = 'M' + pts.map(q => q.join(' ')).join(' L');
  if (!o.nohead) d += ` M${bx} ${by} L${bx - 7 * dx - 4 * dy} ${by - 7 * dy + 4 * dx} M${bx} ${by} L${bx - 7 * dx + 4 * dy} ${by - 7 * dy - 4 * dx}`;
  return el('path', { d, fill: 'none', stroke: o.color || COL.ink, 'stroke-width': 1.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'stroke-dasharray': o.dash }, parent);
}
function loopIcon(parent, x, y) { el('circle', { cx: x, cy: y, r: 11, fill: COL.white }, parent); new P(parent).icon('iterations', 16, COL.ink, x - 8, y - 8); }
const titleOf = L => L.kind === 'unit' ? L.u.title : L.title;
const OY = L => L.oy ?? L.ay;

function layout(node) {
  if (node.kind === 'code') return layoutCode(node);
  if (node.kind === 'gate') return layoutGate(node);
  if (node.kind) return layoutUnit(node);
  if (node.seq) return layoutSeq(node);
  if (node.fork) return layoutFork(node.fork);
  if (node.exchange) return layoutStack(node.exchange, 70, true);
  if (node.column) return layoutStack(node.column, 60, false);
  if (node.membrane) return layoutMembrane(node);
  if (node.section) return layoutSection(node);
  if (node.list) return layoutList(node);
  if (node.grid) return layoutGrid(node);
  if (node.ref) return layoutRef(node);
  if (node.group) return layoutGroup(node);
  if (node.caller) return layoutCaller(node);
  throw new Error('unknown node ' + JSON.stringify(node).slice(0, 80));
}
// one row of a sequence: each step's in axis meets the previous step's out axis
function chainRow(kids, G) {
  let x = 0; const pos = [];
  kids.forEach((k, i) => { const y = i ? pos[i - 1].y + OY(kids[i - 1]) - k.ay : 0; pos.push({ x, y }); x += k.outX + G; });
  const minY = Math.min(...pos.map(p => p.y)); pos.forEach(p => p.y -= minY);
  const n = kids.length - 1;
  return { kids, pos, h: Math.max(...kids.map((k, i) => pos[i].y + k.h)), ay: pos[0].y + kids[0].ay, oy: pos[n].y + OY(kids[n]),
    w: pos[n].x + kids[n].w, outX: pos[n].x + kids[n].outX };
}
const anchorX = k => k.kind === 'unit' ? k.mcx : k.kind === 'code' ? 35 : k.kind === 'gate' ? k.w / 2 : Math.min(40, k.w / 2);
// data lines end on a card's top edge, or above its title where the title would be in the way
const anchorTop = k => k.kind === 'unit' && tw(k.u.title || '', 14, true) < anchorX(k) - 10 ? k.cardTop : 0;
// a sequence: `wrap: n` breaks it into rows of n; `stores` (state other steps read or write) sit in a lane above
function layoutSeq(node) {
  const all = node.seq.map(layout), G = 60;
  const per = node.wrap && node.wrap < all.length ? node.wrap : all.length;
  const rowOf = i => Math.floor(i / per), idx = t => all.findIndex(k => titleOf(k) === t);
  const stores = (node.stores || []).map(s => {
    const links = [...(s.writes || []).map(t => [idx(t), 'w']), ...(s.reads || []).map(t => [idx(t), 'r'])].filter(l => l[0] >= 0);
    return { ...s, links, row: links.length ? rowOf(links[0][0]) : 0 };
  });
  const rows = [];
  for (let i = 0; i < all.length; i += per) {
    const R = chainRow(all.slice(i, i + per), G); R.first = i; R.r = rows.length;
    R.stores = stores.filter(s => s.row === R.r); R.lane = R.stores.length ? 52 + 10 * R.stores.length : 0;
    R.stores.forEach(s => {
      s.lab = wrapText(s.title, 12, true, 240, 1)[0] || ''; s.sw = 48 + tw(s.lab, 12, true);
      const xs = s.links.filter(l => rowOf(l[0]) === R.r).map(l => R.pos[l[0] - i].x + anchorX(all[l[0]]));
      s.want = (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0) - 20;
    });
    let minX = 0; [...R.stores].sort((a, b) => a.want - b.want).forEach(s => { s.x = Math.max(minX, s.want); minX = s.x + s.sw + 28; });
    R.w = Math.max(R.w, minX - 28);
    rows.push(R);
  }
  const loops = (node.loops || []).map(l => ({ ...l, i: idx(l.from), j: idx(l.to), viaL: l.via && rows.length === 1 ? layout(l.via) : null })).filter(l => l.i >= 0 && l.j >= 0);
  let y = 0; const rowY = [], lines = [];
  rows.forEach(R => {
    rowY.push(y + R.lane); let bottom = y + R.lane + R.h;
    loops.forEach((l, k) => { if (rowOf(l.i) !== R.r) return; lines[k] = bottom + 34; bottom = lines[k] + 14; if (l.viaL) bottom += l.viaL.h + 60; });
    R.bottom = bottom; y = bottom + (R.r < rows.length - 1 ? 56 : 0);
  });
  const last = rows[rows.length - 1], wrapped = rows.length > 1;
  const cross = loops.filter(l => rowOf(l.i) !== rowOf(l.j)).length, M = cross ? 26 + 10 * cross : 0; // left margin for loops across rows
  const viaR = Math.max(0, ...loops.filter(l => l.viaL).map(l => { const R = rows[rowOf(l.j)]; return R.pos[l.j - R.first].x + all[l.j].w / 2 + 70 + l.viaL.outX + 24; })); // a loop's card counts in the width
  const w = M + Math.max(viaR, wrapped ? Math.max(...rows.map(R => Math.max(R.w, R.outX + 20))) : last.w);
  const at = i => { const R = rows[rowOf(i)], p = R.pos[i - R.first]; return { x: p.x, y: rowY[R.r] + p.y, k: all[i] }; };
  return { w, h: y, ay: rowY[0] + rows[0].ay, oy: rowY[last.r] + last.oy, outX: wrapped ? w : M + last.outX, inX: M + (all[0].inX || 0), kind: 'seq', kids: all,
    draw(parent, X0, Y) {
      const X = X0 + M;
      if (M) arrow(parent, [[X0, Y + rowY[0] + rows[0].ay], [X, Y + rowY[0] + rows[0].ay]], { nohead: true });
      rows.forEach(R => {
        const RY = Y + rowY[R.r];
        R.stores.forEach((s, si) => {
          const sy = RY - R.lane, cx = X + s.x + 20, ly = sy + 46 + 10 * si;
          const dirs = {}; s.links.forEach(([i, d]) => { if (rowOf(i) === R.r) dirs[i] = (dirs[i] || '') + d; });
          Object.entries(dirs).forEach(([i, d]) => {
            const A = at(+i), kx = X + A.x + anchorX(A.k), ky = Y + A.y + anchorTop(A.k) - 3;
            const pts = [[cx, sy + 38], [cx, ly], [kx, ly], [kx, ky]], blue = { color: COL.slate, dash: '3 4' };
            arrow(parent, d.includes('w') && !d.includes('r') ? pts.slice().reverse() : pts, blue);
            if (d.includes('w') && d.includes('r')) arrow(parent, [[cx, sy + 46], [cx, sy + 38]], { color: COL.slate });
          });
          drawStore(parent, X + s.x, sy, s);
        });
        R.kids.forEach((k, i) => k.draw(parent, X + R.pos[i].x, RY + R.pos[i].y));
        for (let i = 1; i < R.kids.length; i++) {
          const a = R.kids[i - 1], b = R.kids[i], pa = R.pos[i - 1], pb = R.pos[i];
          arrow(parent, [[X + pa.x + a.outX, RY + pa.y + OY(a)], [X + pb.x + (b.inX || 0) - (b.kind === 'fork' ? 0 : 2), RY + pb.y + b.ay]], { nohead: b.kind === 'fork' });
        }
        if (R.r < rows.length - 1) {
          const N = rows[R.r + 1], ex = X + R.outX, ey = RY + R.oy, cy = Y + R.bottom + 28, ny = Y + rowY[N.r] + N.ay;
          arrow(parent, [[ex, ey], [ex + 20, ey], [ex + 20, cy], [X - 12, cy], [X - 12, ny], [X + (N.kids[0].inX || 0) - 2, ny]]);
        }
      });
      if (wrapped && M + last.outX < w) arrow(parent, [[X + last.outX, Y + rowY[last.r] + last.oy], [X0 + w, Y + rowY[last.r] + last.oy]], { nohead: true });
      let rail = 0;
      loops.forEach((l, k) => {
        const A = at(l.i), B = at(l.j);
        const fx = X + A.x + A.k.w / 2, fy = Y + A.y + A.k.h + 4, tx = X + B.x + B.k.w / 2, ty = Y + B.y + B.k.h + 4, ly = Y + lines[k];
        if (rowOf(l.i) !== rowOf(l.j)) { // across rows: down, out to the left margin, along to the target row, in
          const rx = X - 22 - 10 * rail, ty2 = Y + rows[rowOf(l.j)].bottom + 10 - 5 * rail; rail++;
          arrow(parent, [[fx, fy], [fx, ly], [rx, ly], [rx, ty2], [tx, ty2], [tx, ty]]); loopIcon(parent, (fx + X) / 2, ly); return;
        }
        if (!l.viaL) { arrow(parent, [[fx, fy], [fx, ly], [tx, ly], [tx, ty]]); loopIcon(parent, (fx + tx) / 2, ly); return; }
        const v = l.viaL, vx = tx + 70, vy = ly + 40;
        v.draw(parent, vx, vy);
        arrow(parent, [[fx, fy], [fx, ly], [vx - 30, ly], [vx - 30, vy + v.ay], [vx - 2, vy + v.ay]]);
        const by = vy + v.h + 24;
        arrow(parent, [[vx + v.outX, vy + OY(v)], [vx + v.outX + 20, vy + OY(v)], [vx + v.outX + 20, by], [tx, by], [tx, ty]]);
        loopIcon(parent, (tx + vx + v.outX) / 2, by);
      });
    } };
}
function layoutFork(list) {
  const kids = list.map(layout), G = 56;
  let y = 0; const ys = kids.map(k => { const v = y; y += k.h + G; return v; });
  const axes = kids.map((k, i) => ys[i] + k.ay), outs = kids.map((k, i) => ys[i] + OY(k));
  const ay = (axes[0] + axes[axes.length - 1]) / 2;
  const maxOut = Math.max(...kids.map(k => k.outX));
  const mergeX = 60 + maxOut + 40, w = mergeX + 30;
  return { w, h: y - G, ay, outX: w, kind: 'fork',
    draw(parent, X, Y) {
      arrow(parent, [[X, Y + ay], [X + 30, Y + ay]], { nohead: true });
      arrow(parent, [[X + 30, Y + axes[0]], [X + 30, Y + axes[axes.length - 1]]], { nohead: true });
      arrow(parent, [[X + mergeX, Y + Math.min(...outs)], [X + mergeX, Y + Math.max(...outs)]], { nohead: true });
      arrow(parent, [[X + mergeX, Y + ay], [X + w, Y + ay]], { nohead: true });
      kids.forEach((k, i) => {
        k.draw(parent, X + 60, Y + ys[i]);
        arrow(parent, [[X + 30, Y + axes[i]], [X + 58 + (k.inX || 0), Y + axes[i]]]);
        arrow(parent, [[X + 60 + k.outX, Y + outs[i]], [X + mergeX, Y + outs[i]]], { nohead: true });
      });
    } };
}
function layoutStack(list, G, exchange) {
  const kids = list.map(layout);
  let y = 0; const ys = kids.map(k => { const v = y; y += k.h + G; return v; });
  const w = Math.max(...kids.map(k => k.w)), h = y - G;
  if (exchange) return { w, h, ay: h / 2, outX: w + 15, kind: 'stack',
    draw(parent, X, Y) {
      kids.forEach((k, i) => k.draw(parent, X, Y + ys[i]));
      for (let i = 1; i < kids.length; i++) {
        const a = kids[i - 1], b = kids[i], ax = X + Math.min(a.w, b.w) - 90;
        arrow(parent, [[ax, Y + ys[i - 1] + a.h + 6], [ax, Y + ys[i] + (b.cardTop || 0) - 6]]);
        arrow(parent, [[ax + 24, Y + ys[i] + (b.cardTop || 0) - 6], [ax + 24, Y + ys[i - 1] + a.h + 6]]);
      }
    } };
  // a column of alternatives: rails on both sides, one way in and one hand-off out, both at the first one's axis
  if (kids.length === 1) return kids[0];
  const L = 18, railX = L + Math.max(...kids.map(k => Math.max(k.w, k.outX))) + 16;
  const ins = kids.map((k, i) => ys[i] + k.ay), outs = kids.map((k, i) => ys[i] + OY(k));
  return { w: railX, h, ay: ins[0], oy: outs[0], outX: railX, kind: 'stack',
    draw(parent, X, Y) {
      arrow(parent, [[X, Y + ins[0]], [X, Y + ins[ins.length - 1]]], { nohead: true });
      arrow(parent, [[X + railX, Y + outs[0]], [X + railX, Y + outs[outs.length - 1]]], { nohead: true });
      kids.forEach((k, i) => {
        k.draw(parent, X + L, Y + ys[i]);
        arrow(parent, [[X, Y + ins[i]], [X + L + (k.inX || 0) - 2, Y + ins[i]]]);
        arrow(parent, [[X + L + k.outX, Y + outs[i]], [X + railX, Y + outs[i]]], { nohead: true });
      });
    } };
}
function layoutMembrane(node) {
  const b = layout(node.body), top = node.loop ? 52 : 0;
  const w = 28 + Math.max(b.w, b.outX) + 72 - 28, h = top + 56 + b.h + 30, ay = top + 56 + b.ay, oy = top + 56 + OY(b);
  return { w, h, ay, oy, outX: w + 12, kind: 'membrane', title: node.membrane,
    draw(parent, X, Y) {
      const g = el('g', {}, parent);
      hit(el('rect', { x: X, y: Y + top, width: w, height: h - top, rx: 24, fill: COL.mem, stroke: COL.memInk, 'stroke-width': 1.5 }, g), { part: 'membrane', title: node.membrane, note: node.note });
      const t = el('text', { x: X + 20, y: Y + top + 26, 'font-size': 14, 'font-weight': 600, fill: COL.memInk }, g); t.textContent = node.membrane;
      b.draw(g, X + 28, Y + top + 56);
      if (28 + b.outX < w - 12) arrow(g, [[X + 28 + b.outX, Y + oy], [X + w - 12, Y + oy]], { nohead: true });
      el('circle', { cx: X + w, cy: Y + oy, r: 11, fill: COL.white, stroke: COL.memInk, 'stroke-width': 1.5 }, g);
      el('path', { d: `M${X + w - 3} ${Y + oy - 5} L${X + w + 5} ${Y + oy} L${X + w - 3} ${Y + oy + 5} Z`, fill: COL.memInk }, g);
      if (node.loop) { arrow(g, [[X + w - 80, Y + top], [X + w - 80, Y + 12], [X + 80, Y + 12], [X + 80, Y + top - 2]]); loopIcon(g, X + w / 2, Y + 12); }
    } };
}
function layoutGroup(node) {
  if (node.group.kind === 'agent' || node.group.kind === 'call') {
    const u = layoutUnit(node.group, { stack: node.n }); return node.n ? { ...u, h: u.h + 12, ay: u.ay + 12, draw: (p, x, y) => u.draw(p, x, y + 12) } : u;
  }
  if (node.group.kind === 'code') {
    const c = layoutCode(node.group);
    if (!node.n) return c;
    return { ...c, h: c.h + 12, ay: c.ay + 12, outX: c.outX + 12, draw(parent, X, Y) {
      for (const o of [12, 6]) el('rect', { x: X + o, y: Y + c.titleH + 12 - o, width: 70, height: 64, rx: 14, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, parent);
      c.draw(parent, X, Y + 12); const q = new P(el('g', {}, parent)); badge(q, 'stack', '×' + node.n, X + 72, Y + c.titleH);
    } };
  }
  const b = layout(node.group), st = node.n ? 12 : 0;
  const w = 20 + b.outX + 26, h = st + 20 + b.h + 30, ay = st + 20 + b.ay, oy = st + 20 + OY(b);
  return { w, h, ay, oy, outX: w + 2, kind: 'group',
    draw(parent, X, Y) {
      const g = el('g', {}, parent);
      if (node.n) for (const o of [12, 6]) el('rect', { x: X + o, y: Y + st - o, width: w, height: h - st, rx: 22, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, g);
      el('rect', { x: X, y: Y + st, width: w, height: h - st, rx: 22, fill: COL.white, stroke: COL.rule, 'stroke-width': 1.5 }, g);
      b.draw(g, X + 20, Y + st + 20);
      arrow(g, [[X + 20 + b.outX, Y + oy], [X + w, Y + oy]], { nohead: true });
      if (node.n) badge(new P(g), 'stack', '×' + node.n, X + w + 4, Y + st - 10);
    } };
}
function layoutCaller(node) {
  const c = layout(node.caller), s = layout(node.sub), sx = 140, sy = c.h + 96;
  const w = Math.max(c.outX + 40, sx + s.outX + 70), h = sy + s.h;
  return { w, h, ay: c.ay, outX: w, kind: 'caller',
    draw(parent, X, Y) {
      c.draw(parent, X, Y); s.draw(parent, X + sx, Y + sy);
      arrow(parent, [[X + c.outX, Y + c.ay], [X + w, Y + c.ay]], { nohead: true });
      const mcx = X + (c.mcx || c.w / 2);
      arrow(parent, [[mcx, Y + c.h + 3], [mcx, Y + sy - 4]], { dash: '4 4' });
      const rx = X + sx + s.outX + 30, ry = Y + sy + s.ay;
      arrow(parent, [[X + sx + s.outX + 2, ry], [rx, ry], [rx, Y + c.h + 40], [mcx + 30, Y + c.h + 40], [mcx + 30, Y + c.h + 3]], { dash: '4 4' });
    } };
}

// an agent (or call) with the tool-less calls the host makes at its junctions (curators) around it
function drawCurated(root, u, uid, standalone, discX) {
  const g = el('g', {}, root); const p = new P(g);
  const a = (u.kind === 'agent' ? drawAgent : drawCall)(p, u, uid, standalone, discX);
  if (!u.curators) return { a, ox: 0, oy: 0 };
  const C = u.curators;
  const ins = (C.in || []).map(c => layoutUnit(c));
  const ups = [...(C.call || []).map(c => ['call', layoutUnit(c)]), ...(C.end || []).map(c => ['end', layoutUnit(c)])];
  const rowW = Ls => Ls.reduce((s, L) => s + L.w + 50, -50);
  // with curators above, the in curators join that row on the left (no empty corner over them)
  const inRow = ups.length > 0 && ins.length > 0;
  const ox = inRow ? 60 : Math.max(0, ...ins.map(L => L.outX)) + 110;
  const top = ups.length ? Math.max(...ups.map(u => u[1].h), ...(inRow ? ins.map(L => L.h) : [])) + 150 : 0;
  const oy = top + 40;
  g.setAttribute('transform', `translate(${ox},${oy})`);
  const amber = { color: COL.amber, dash: '4 4' }, lk = L => L.u && L.u.cosmetic ? { color: COL.mute, dash: '2 4' } : amber; // cosmetic: grey, the agent never sees it
  const tb = ox + a.mcx, calls = ups.filter(u => u[0] === 'call').length;
  const mid = ox + (a.ringLeft + a.barX + 46) / 2; // natural width: a moved hand-off must not move the row // the row of curators sits centred over the whole agent
  let ux = (ups.length === 1 ? (ups[0][0] === 'end' ? ox + a.barX : tb) : mid) - rowW(ups.map(u => u[1])) / 2, nc = 0;
  if (inRow) { // right to left from the row's start, each out lane clear of the agent
    let ix = Math.min(ux - 50, ox - 50 - 10 * (ins.length - 1) - 30 - Math.max(...ins.map(L => L.outX - L.w)));
    ins.slice().reverse().forEach((L, k) => { const i = ins.length - 1 - k; ix -= L.w; const x = ix, tx = Math.min(x + L.w + 25, ox - 50 - 10 * i); // lane in the gap after the card
      L.draw(root, x, 0); arrow(root, [[x + L.outX, L.ay], [tx, L.ay], [tx, oy], [ox + 10, oy]], lk(L)); ix -= 50; });
  } else {
    let iy = oy - (ins.reduce((s, L) => s + L.h + 50, -50)) / 2; // one lane each, the upper ones further right
    ins.forEach((L, i) => { const y = iy, tx = ox - 50 - 14 * i, ey = oy + 6 * (i - (ins.length - 1) / 2); iy += L.h + 50; L.draw(root, 0, y); arrow(root, [[L.outX, y + L.ay], [tx, y + L.ay], [tx, ey], [ox + 10, ey]], lk(L)); });
  }
  ups.forEach(([j, L]) => {
    L.draw(root, ux, 0); const cx = ux + L.w / 2;
    if (j === 'call') { const x = tb + (nc - (calls - 1) / 2) * 18, y = L.h + 30 + 12 * nc++;
      const straight = Math.abs(cx - x) < 2 || (x > ux + 24 && x < ux + L.w - 24); // the lane lies under the curator: drop straight from its edge
      arrow(root, straight ? [[x, L.h + 4], [x, oy + a.mtop - 36]] : [[cx, L.h + 4], [cx, y], [x, y], [x, oy + a.mtop - 36]], lk(L)); }
    else arrow(root, Math.abs(cx - ox - a.barX) < 2 ? [[cx, L.h + 4], [cx, oy - (famsOf(u, 'end').length ? 64 : 22)]] : [[cx, L.h + 4], [cx, oy - 80], [ox + a.barX, oy - 80], [ox + a.barX, oy - 22]], lk(L));
    ux += L.w + 50;
  });
  // result curators hang below the result triangle, the link clear of its chips and of the card's title
  const below = 29 + Math.ceil(famsOf(u, 'result').length / 3) * 28 + 4;
  (C.result || []).forEach(c => { const L = layoutUnit(c, { stack: c.n }); const cx = ox + a.resultX, x = cx - L.w / 2, y = oy + below + 100;
    L.draw(root, x, y); arrow(root, [[cx, y - 4], [cx, oy + below]], lk(L)); });
  return { a, ox, oy };
}

// ---------- a whole harness
function drawHarness(doc, svg) {
  UNITS = [];
  const tree = JSON.parse(JSON.stringify(doc.tree));
  const root = el('g', {}, svg);
  let W, H;
  if (tree.kind && tree.kind !== 'code' && tree.kind !== 'gate') { // one model: drawn standalone, with ■ at the end
    drawCurated(root, tree, register(tree), true);
    return fit(svg, measure(root));
  }
  if (doc.cycle && tree.seq) {
    const first = tree.seq[0], last = tree.seq[tree.seq.length - 1];
    tree.loops = [...(tree.loops || []), { from: last.title, to: first.title }];
  }
  const L = layout(tree);
  const x0 = 40, y0 = 20;
  if (!doc.cycle && !tree.grid) {
    el('circle', { cx: 6, cy: y0 + L.ay, r: 6, fill: COL.ink }, root);
    arrow(root, [[14, y0 + L.ay], [x0 + (L.inX || 0) - 2, y0 + L.ay]], { nohead: L.kind === 'fork' });
  }
  L.draw(root, x0, y0);
  if (!doc.cycle && !tree.grid) {
    const ex = x0 + L.outX + 44, ey = y0 + OY(L);
    arrow(root, [[x0 + L.outX, ey], [ex - 2, ey]]);
    el('circle', { cx: ex + 14, cy: ey, r: 14, fill: COL.ink }, root);
    el('rect', { x: ex + 9, y: ey - 5, width: 10, height: 10, rx: 2, fill: COL.white }, root);
  }
  return fit(svg, measure(root));
}
function measure(g) { const b = g.getBBox(); return { x: b.x, y: b.y, w: b.width, h: b.height }; }
function fit(svg, b) { const pad = 24; svg.setAttribute('viewBox', `${b.x - pad} ${b.y - pad} ${b.w + 2 * pad} ${b.h + 2 * pad}`); svg.setAttribute('width', b.w + 2 * pad); svg.setAttribute('height', b.h + 2 * pad); return b; }

// drag to pan, wheel or pinch to zoom (around the pointer), double-click to fit; a drag never counts as a click
function panZoom(svg, canvas) {
  let vb0 = null, vb = null, drag = null, moved = false;
  const set = () => svg.setAttribute('viewBox', vb.map(v => v.toFixed(2)).join(' '));
  const size = () => { const r = canvas.getBoundingClientRect(); return [r.width || 1, r.height || 1]; };
  const show = scale => { const [cw, ch] = size(), cx = vb ? vb[0] + vb[2] / 2 : vb0[0] + vb0[2] / 2, cy = vb ? vb[1] + vb[3] / 2 : vb0[1] + vb0[3] / 2;
    vb = [cx - cw / scale / 2, cy - ch / scale / 2, cw / scale, ch / scale]; set(); };
  const fit = () => { const [cw, ch] = size(); vb = null; show(Math.min(cw / vb0[2], ch / vb0[3], 1.5)); };
  const reset = () => { // after every new drawing: take its viewBox as the whole, fill the canvas, fit
    vb0 = (svg.getAttribute('viewBox') || '0 0 100 100').split(/\s+/).map(Number); svg.dataset.vb0 = vb0.join(' ');
    svg.removeAttribute('width'); svg.removeAttribute('height'); svg.style.width = '100%'; svg.style.height = '100%'; svg.style.maxWidth = ''; fit(); };
  canvas.classList.add('pz');
  canvas.addEventListener('wheel', ev => {
    if (!vb) return; ev.preventDefault();
    const r = canvas.getBoundingClientRect(), fx = (ev.clientX - r.left) / r.width, fy = (ev.clientY - r.top) / r.height;
    const k = Math.exp(Math.max(-0.5, Math.min(0.5, ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0015))));
    const w = Math.min(Math.max(vb[2] * k, vb0[2] / 40), vb0[2] * 4), h = w * vb[3] / vb[2];
    vb = [vb[0] + fx * (vb[2] - w), vb[1] + fy * (vb[3] - h), w, h]; set();
  }, { passive: false });
  canvas.addEventListener('pointerdown', ev => { if (ev.button !== 0) return; drag = [ev.clientX, ev.clientY, vb[0], vb[1]]; moved = false; });
  window.addEventListener('pointermove', ev => {
    if (!drag) return; const dx = ev.clientX - drag[0], dy = ev.clientY - drag[1];
    if (!moved && Math.hypot(dx, dy) < 4) return;
    moved = true; canvas.classList.add('panning'); const s = vb[2] / size()[0];
    vb[0] = drag[2] - dx * s; vb[1] = drag[3] - dy * s; set();
  });
  window.addEventListener('pointerup', () => { drag = null; canvas.classList.remove('panning'); });
  svg.addEventListener('click', ev => { if (moved) { ev.stopImmediatePropagation(); moved = false; } }, true);
  canvas.addEventListener('dblclick', ev => { if (!ev.target.closest('.hit')) fit(); });
  return { reset, fit, one: () => show(1) };
}

// ---------- pages
async function json(url) { const r = await fetch(url, { cache: 'no-cache' }); if (!r.ok) throw new Error(url + ' ' + r.status); return r.json(); }
const app = () => document.getElementById('app');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const svgIcon = (name, size, cls) => `<svg viewBox="0 0 24 24" width="${size}" height="${size}" class="${cls || ''}">${ICONS[name] || ''}</svg>`;

let FILTER = 'all';
const GROUPS = { all: e => true, coding: e => e.group === 'coding', specialized: e => e.group === 'specialized', systems: e => !!e.notation };
const num = i => String(i + 1).padStart(2, '0');
async function gallery() {
  const all = INDEX.entries;
  const list = all.map((e, i) => [e, i]).filter(([e]) => GROUPS[FILTER](e));
  const n = k => all.filter(GROUPS[k]).length;
  const fi = Math.max(0, all.findIndex(e => e.id === 'hermes')), fe = all[fi];
  app().innerHTML = `<section class="hero wrap"><div class="hero-text">
      <div class="eyebrow"><i class="dot"></i>Harness atlas</div>
      <h1>${all.length} agent harnesses, rebuilt in Fausth and drawn from their own files.</h1>
      <p class="lede">Each entry is a real harness (coding agents, browser agents, research pipelines, multi-agent systems) whose rebuild replays the original's recorded traffic token for token. Every drawing follows one grammar: the model, its tools, and in amber the places the harness steps in. Open one and click any part to see its prompt, tool schemas, hooks and numbers.</p>
      <dl class="stats"><div><dt>Entries</dt><dd>${all.length}</dd></div><div><dt>Coding</dt><dd>${n('coding')}</dd></div><div><dt>Specialized</dt><dd>${n('specialized')}</dd></div><div><dt>Systems</dt><dd>${n('systems')}</dd></div></dl></div>
      <a class="feature" href="#/${fe.id}"><div class="feature-art"></div><div class="feature-cap"><span>#${num(fi)} · ${esc(fe.name)}</span><span>Open →</span></div></a>
    </section>
    <section class="wrap">
      <div class="filters">${Object.keys(GROUPS).map(c => `<button data-f="${c}" class="${c === FILTER ? 'on' : ''}">${c}<span>${n(c)}</span></button>`).join('')}</div>
      <div class="grid"></div>
    </section>
    <section class="wrap papers" hidden><h2>Drawn from papers</h2><p class="lede">Harnesses whose code is not out yet, drawn from what their authors published. Nothing here is replayed or proven: every mechanism is marked unproven until the code can be read and recorded.</p><div class="grid"></div></section>`;
  app().querySelectorAll('.filters button').forEach(b => b.onclick = () => { FILTER = b.dataset.f; gallery(); });
  json(`data/${fe.id}.json`).then(doc => { const svg = el('svg', { xmlns: NS }); app().querySelector('.feature-art').appendChild(svg); drawHarness(doc, svg); svg.removeAttribute('width'); svg.removeAttribute('height'); svg.querySelectorAll('.hit').forEach(n => n.classList.remove('hit')); });
  json('maps/index.json').then(ix => { // paper-only maps: cards that open in the Draw view
    const sec = app().querySelector('.papers'); if (!sec || !ix.maps.length) return; sec.hidden = false;
    for (const m of ix.maps) {
      const a = document.createElement('a'); a.className = 'card'; a.href = `#/draw?src=${m.file}&view`; a.title = m.note;
      a.innerHTML = `<div class="card-top"><span class="no">paper</span><span class="cat">${esc(m.by)}</span></div><div class="thumb"></div>
        <div class="card-foot"><h3>${esc(m.name)}</h3><span class="ver">unproven</span><span class="nota">${esc(m.lineage)}</span></div>`;
      sec.querySelector('.grid').appendChild(a);
      json(m.file).then(doc => { const svg = el('svg', { xmlns: NS }); a.querySelector('.thumb').appendChild(svg);
        drawHarness({ tree: doc.tree }, svg); svg.removeAttribute('width'); svg.removeAttribute('height'); svg.querySelectorAll('.hit').forEach(n => n.classList.remove('hit')); });
    }
  }).catch(() => {});
  const grid = app().querySelector('.grid');
  for (const [e, i] of list) {
    const a = document.createElement('a'); a.className = 'card'; a.href = '#/' + e.id;
    a.innerHTML = `<div class="card-top"><span class="no">#${num(i)}</span><span class="cat">${esc(e.category)}</span></div><div class="thumb"></div>
      <div class="card-foot"><h3>${esc(e.name)}</h3><span class="ver">${esc(e.version)}</span>${e.notation ? `<span class="nota">${esc(e.notation)}</span>` : ''}</div>`;
    grid.appendChild(a);
    json(`data/${e.id}.json`).then(doc => {
      const svg = el('svg', { xmlns: NS }); a.querySelector('.thumb').appendChild(svg);
      drawHarness(doc, svg); svg.removeAttribute('width'); svg.removeAttribute('height');
      svg.querySelectorAll('.hit').forEach(n => n.classList.remove('hit'));
    });
  }
}
async function detail(id) {
  DOC = await json(`data/${id}.json`);
  const d = DOC, i = INDEX.entries.findIndex(e => e.id === id);
  const facts = [['Category', d.category], ['Lineage', d.notation], ['Runner', d.runner], ['API', d.api]].filter(f => f[1]);
  app().innerHTML = `<div class="detail"><section class="stage">
    <nav class="crumbs"><a href="#/">Index</a><span>/</span>${esc(d.group || '')}<span>/</span>#${num(i)}</nav>
    <div class="title"><h1>${esc(d.name)}</h1><span class="ver">${esc(d.version)}</span></div>
    <dl class="facts">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}<div><dt>Source</dt><dd><a href="${d.folder}">files on GitHub ↗</a></dd></div></dl>
    <div class="toolbar"><div class="zoom"><button data-z="fit">Fit</button><button data-z="1">100 %</button></div><span class="hint">Drag to move · scroll to zoom · double-click to fit · click a part</span></div>
    <div class="canvas"></div></section><aside class="panel"></aside></div>`;
  const svg = el('svg', { xmlns: NS }); app().querySelector('.canvas').appendChild(svg);
  const box = drawHarness(d, svg);
  const pz = panZoom(svg, app().querySelector('.canvas')); pz.reset();
  const zoom = z => { app().querySelectorAll('.zoom button').forEach(b => b.classList.toggle('on', b.dataset.z === z)); z === 'fit' ? pz.fit() : pz.one(); };
  app().querySelectorAll('.zoom button').forEach(b => b.onclick = () => zoom(b.dataset.z));
  zoom('fit');
  svg.addEventListener('click', ev => {
    const t = ev.target.closest('.hit'); svg.querySelectorAll('.sel').forEach(n => n.classList.remove('sel'));
    if (!t) { panel(null); return; }
    t.classList.add('sel'); panel(JSON.parse(t.dataset.hit));
  });
  panel(null);
}
function fileOf(u) { return u && u.file ? DOC.files[u.file] : null; }
function famPill(f) { const F = FAMILIES[f]; return `<span class="fam">${svgIcon(FI[f] || 'dot-fill', 14)}${esc(F ? F[0] : f)}</span>`; }
function panel(h) {
  const el_ = app().querySelector('.panel'); const d = DOC;
  if (!h) {
    const nums = Object.entries(d.numbers || {}).map(([k, v]) => `<tr><td>${esc(NUMBER_LABELS[k] || k)}<div class="bar"><i style="width:${(100 * v.rank / v.of).toFixed(0)}%"></i></div></td><td class="num">${fmt(v.value)}<br><span class="sub">${v.rank} of ${v.of}</span></td></tr>`).join('');
    el_.innerHTML = `<h2>${esc(d.name)}</h2><div class="sub">Click any part of the drawing to see its data.</div>
      ${nums ? `<h3>Atlas numbers</h3><table>${nums}</table><div class="sub">The bar shows where it ranks among the 43 entries (longer = larger).</div>` : ''}
      <h3>How to read it</h3><div class="sub">Black pill: the model with its context. White box: its tools. Arrows: request and result. Amber: where the harness steps in (rings, triangles, chips); grey or dashed: nothing there. Blue badges: prompt size, tool-schema size, tool count, step cap. Bar before the end: stop hook (solid blocks, dotted doesn't). Green boxes host another lineage; stacked cards run in parallel; ⟳ is a loop the program runs. A stacked chip has several hooks of that family; a dashed chip is unproven, a grey one off. Blue cylinders are state the steps share (dashed: writes and reads).</div>
      <h3>Hook families</h3><div class="legend">${Object.entries(FAMILIES).map(([k, F]) => `${svgIcon(FI[k], 18)}<div><b>${esc(F[0])}</b>: ${esc(F[2])}</div>`).join('')}</div>`;
    return;
  }
  const u = h.u !== undefined ? UNITS[h.u] : null, f = fileOf(u);
  const head = u ? `<h2>${esc(u.title || d.name)}</h2><div class="sub">${f ? `<a href="${f.url}">${esc(f.file)}</a>` : 'no harness file'}${f && f.name ? ' · ' + esc(f.name) : ''}</div>` : '';
  if (h.part === 'model') {
    const ins = u && u.instructions ? `${u.does ? `<p>${esc(u.does)}</p>` : ''}<h3>This task's instructions (sent as \${INSTRUCTIONS})</h3><pre>${esc(u.instructions.text)}</pre>${u.instructions.more ? `<div class="sub">${esc(u.instructions.more)}</div>` : ''}${typeof proofList === 'function' ? proofList(u.instructions.source) : ''}` : '';
    el_.innerHTML = head + ins + (f ? `<h3>${ins ? 'The shared file\'s prompt' : 'System prompt'} · ${f.prompt_chars.toLocaleString()} chars in the file${u.prompt ? ` · ${u.prompt} sent (atlas)` : ''}</h3><pre>${esc(f.prompt) || '(none)'}</pre>
      ${Object.keys(f.settings).length ? `<h3>Settings</h3><pre>${esc(JSON.stringify(f.settings, null, 2))}</pre>` : ''}` : '<div class="sub">A model call this rebuild has no file for.</div>');
  } else if (h.part === 'tools') {
    const tools = (f ? f.tools : []).filter(t => !h.cat || t.cat === h.cat);
    el_.innerHTML = head + `<h3>${u.tools} tools${u.schema ? ` · ${u.schema} of schemas` : ''}</h3>` + tools.map(t => `<details><summary>${esc(t.name)} <span class="sub">${esc(t.cat)}${t.offered === false || typeof t.offered === 'string' ? ' · offered on demand' : ''}</span></summary><pre>${esc(t.description)}</pre><pre>${esc(JSON.stringify(t.input, null, 2))}</pre></details>`).join('');
  } else if (h.part === 'limits') {
    el_.innerHTML = head + `<h3>Limits</h3><pre>${esc(JSON.stringify(f ? f.limits : {}, null, 2))}</pre>`;
  } else if (h.part === 'junction') {
    const [name, desc] = JUNCTIONS[h.j];
    let items = '';
    const fam = it => !h.f || it.family === h.f;
    if (u.source === 'catalogue') {
      const rows = d.interventions.filter(r => r.junction === h.j && fam(r));
      items = rows.map(r => { const hid = r.source === 'hook' ? r.what.replace(/^hook /, '').split(' (')[0] : null; const hk = hid && f ? f.hooks.find(x => x.id === hid) : null;
        return `<details ${rows.length < 4 ? 'open' : ''}><summary>${famPill(r.family)} ${esc(r.what)}</summary><div class="sub">${r.source === 'hook' ? 'a hook in the harness file' : 'built into the original (catalogued mechanism)'}${r.note ? ': ' + esc(r.note) : ''}</div>${hk ? `${hk.handler ? `<div>${esc(hk.handler)}</div>` : ''}<pre>${esc(hk.yaml)}</pre>` : ''}</details>`; }).join('');
    } else if (f) {
      const hs = f.hooks.filter(x => x.junction === h.j && fam(x));
      items = hs.map(x => `<details open><summary>${famPill(x.family)} ${esc(x.id || x.run)}</summary>${x.handler ? `<div>${esc(x.handler)}</div>` : ''}<pre>${esc(x.yaml)}</pre></details>`).join('');
      if (u.source === 'hand') items = `<div class="sub">The families of this unit are set by hand (tools/site/systems.yaml).</div>` + items;
    }
    items += (u.extra || []).filter(e => e.junction === h.j && fam(e)).map(e => `<details open><summary>${famPill(e.family)}${e.status && e.status !== 'live' ? ` <span class="st st-${esc(e.status)}">${esc(e.status)}</span>` : ''} ${esc(e.what)}</summary>${e.note ? `<div class="sub">${esc(e.note)}</div>` : ''}${typeof proofList === 'function' ? proofList(e.proof) : ''}</details>`).join('');
    el_.innerHTML = head + `<h3>${name}${h.f ? ' · ' + esc((FAMILIES[h.f] || [h.f])[0]) : ''}</h3><div class="sub">${esc(desc)}</div>${items || '<div class="sub">Nothing steps in here.</div>'}`;
  } else if (h.part === 'code') {
    el_.innerHTML = `<h2>${esc(h.title)}</h2><div class="sub">A program step: the host's code, no model call. See the runner in <a href="${d.folder}">the entry's folder</a>.</div>`;
  } else if (['store', 'gate', 'list', 'ref', 'section'].includes(h.part)) {
    drawPanelInfo(h, el_);
  } else if (h.part === 'membrane') {
    el_.innerHTML = `<h2>${esc(h.title)}</h2><div class="sub">A step of the program that hosts another lineage: the program starts it and takes its result.</div>`;
  }
}
const fmt = v => (Math.round(v * 10) / 10).toLocaleString();

async function route() {
  const id = location.hash.replace(/^#\/?/, '');
  window.scrollTo(0, 0);
  document.querySelectorAll('.top nav a[data-nav]').forEach(a => a.classList.toggle('on', id.split(/[/?]/)[0] === a.dataset.nav || (!id && a.dataset.nav === '')));
  if (id === 'howto') howtoPage();
  else if (id === 'draw' || id.startsWith('draw/') || id.startsWith('draw?')) await drawPage(id.replace(/^draw\/?/, ''));
  else if (id) await detail(id); else await gallery();
}
(async () => {
  ICONS = await json('octicons.json');
  INDEX = await json('data/index.json');
  FAMILIES = Object.fromEntries(INDEX.families.map(f => [f[0], [f[1], f[2], f[3]]]));
  window.addEventListener('hashchange', route);
  route();
})();
