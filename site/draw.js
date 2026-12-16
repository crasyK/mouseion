// Mouseion site: the Draw page (any harness as a JSON map, no Fausth needed) and the How-to page.
// Loaded after app.js; uses its renderer (drawHarness) and helpers.
'use strict';

const EXAMPLES = {
  agent: { name: 'A coding agent', lineage: 'Agent', tree: {
    kind: 'agent', tools: 9, prompt: '6.2k', schema: '9.1k', cap: 50,
    caps: ['read', 'edit', 'write / create', 'shell / code exec', 'search files', 'web', 'plans / todos / goals'],
    J: { in: { squeeze: 'compaction at 80 % of the window', inject: 'AGENTS.md, date and OS' },
      reply: { reask: 'an empty reply is asked again' },
      call: { guard: 'shell commands need approval' },
      result: { trim: 'tool output cut at 30k chars' },
      end: { finish: 'the todo list must be done' } },
    stop: 'block' } },
  workflow: { name: 'Plan, apply, review', lineage: 'Workflow', tree: {
    seq: [
      { kind: 'call', title: 'plan', prompt: '1.1k', J: { reply: { reask: 'the plan must parse as JSON' } } },
      { kind: 'code', title: 'apply' },
      { kind: 'agent', title: 'review', tools: 2, caps: ['read', 'finish'] } ],
    loops: [{ from: 'review', to: 'plan' }] } },
  system: { name: 'A research team', lineage: 'Workflow(AgenticSystem)', tree: {
    seq: [
      { kind: 'call', title: 'brief' },
      { membrane: 'research', body: {
        caller: { kind: 'agent', title: 'lead', tools: 2, caps: ['subagents', 'finish'], J: { call: { spawn: 'research(topic) starts a researcher' }, reply: { limit: 'at most 6 rounds' } } },
        sub: { n: '4', group: { kind: 'agent', title: 'researcher', tools: 2, caps: ['web', 'read'], J: { end: { squeeze: 'notes compressed on the way out' } }, stop: 'non' } } } },
      { kind: 'call', title: 'report' } ] } },
  curators: { name: 'An agent with curators', tree: {
    kind: 'agent', tools: 6, caps: ['read', 'edit', 'shell / code exec', 'memory'],
    J: { in: { inject: 'recalled memories' }, call: { guard: 'a reviewer model checks risky calls' } },
    curators: { in: [{ kind: 'call', title: 'recall' }], call: [{ kind: 'call', title: 'review' }], end: [{ kind: 'call', title: 'remember' }] } } },
};

// ---------- a map: check and normalise
const NODE_KEYS = ['seq', 'fork', 'exchange', 'column', 'membrane', 'group', 'caller'];
function normMap(m) {
  const errors = [], warns = [];
  if (!m || typeof m !== 'object') return { errors: ['The map must be a JSON object with a "tree".'], warns };
  if (!m.tree) errors.push('Missing "tree".');
  const walk = (n, path) => {
    if (!n || typeof n !== 'object' || Array.isArray(n)) { errors.push(`${path}: expected an object`); return; }
    if (n.kind) {
      if (!['agent', 'call', 'code'].includes(n.kind)) { errors.push(`${path}.kind: "${n.kind}" (use agent, call or code)`); return; }
      if (n.kind === 'code') { if (!n.title) warns.push(`${path}: a code step should have a title`); return; }
      const notes = {}, J = {};
      for (const [j, v] of Object.entries(n.J || {})) {
        if (!JUNCTIONS[j]) { errors.push(`${path}.J.${j}: unknown junction (in, reply, call, result, end)`); continue; }
        if (n.kind === 'call' && (j === 'call' || j === 'result')) warns.push(`${path}.J.${j}: a call has no tools, so "${j}" is not drawn`);
        const entries = Array.isArray(v) ? v.map(f => [f, 1]) : Object.entries(v || {});
        J[j] = {};
        for (const [f, x] of entries) {
          if (!FI[f]) { errors.push(`${path}.J.${j}: unknown family "${f}"`); continue; }
          J[j][f] = typeof x === 'number' ? x : 1;
          if (typeof x === 'string') (notes[j] = notes[j] || []).push([f, x]);
        }
      }
      n.J = J; n.notes = notes;
      n.caps = (n.caps || []).map(c => { if (CAPI[c]) return c; warns.push(`${path}.caps: unknown capability "${c}", drawn as "other"`); return 'other'; });
      if (n.kind === 'agent' && n.tools == null) n.tools = n.caps.length;
      if (n.stop && !['block', 'non', 'none'].includes(n.stop)) { errors.push(`${path}.stop: "${n.stop}" (use block, non or none)`); }
      if (!n.stop) n.stop = 'none';
      for (const k of ['prompt', 'schema']) if (n[k] != null) n[k] = String(n[k]);
      if (n.curators) for (const [j, list] of Object.entries(n.curators)) (list || []).forEach((c, i) => walk(c, `${path}.curators.${j}[${i}]`));
      return;
    }
    const k = NODE_KEYS.find(k => k in n);
    if (!k) { errors.push(`${path}: a node needs "kind" or one of ${NODE_KEYS.join(', ')}`); return; }
    if (k === 'seq' || k === 'fork' || k === 'exchange' || k === 'column') {
      if (!Array.isArray(n[k]) || !n[k].length) { errors.push(`${path}.${k}: expected a non-empty list`); return; }
      n[k].forEach((c, i) => walk(c, `${path}.${k}[${i}]`));
      if (k === 'seq') (n.loops || []).forEach((l, i) => { if (l.via) walk(l.via, `${path}.loops[${i}].via`); });
    } else if (k === 'membrane') { if (!n.body) errors.push(`${path}: a membrane needs a "body"`); else walk(n.body, path + '.body'); }
    else if (k === 'group') { walk(n.group, path + '.group'); if (n.n != null) n.n = String(n.n); }
    else if (k === 'caller') { walk(n.caller, path + '.caller'); if (!n.sub) errors.push(`${path}: a caller needs a "sub"`); else walk(n.sub, path + '.sub'); }
  };
  if (m.tree) walk(m.tree, 'tree');
  return { errors, warns, map: m };
}

// ---------- links: #/draw/<base64url of the JSON>, or #/draw?src=<url of a JSON file>
const b64e = s => { const b = new TextEncoder().encode(s); let t = ''; b.forEach(c => t += String.fromCharCode(c)); return btoa(t).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); };
const b64d = s => { const t = atob(s.replace(/-/g, '+').replace(/_/g, '/')); return new TextDecoder().decode(Uint8Array.from(t, c => c.charCodeAt(0))); };

function renderMap(m, svg) {
  svg.innerHTML = '';
  const r = normMap(JSON.parse(JSON.stringify(m)));
  if (r.errors.length) return r;
  drawHarness({ tree: r.map.tree, cycle: !!r.map.cycle }, svg);
  return r;
}

async function drawPage(arg) {
  let text = JSON.stringify(EXAMPLES.agent, null, 2);
  try {
    if (arg && arg.startsWith('?src=')) text = JSON.stringify(await json(decodeURIComponent(arg.slice(5))), null, 2);
    else if (arg) text = JSON.stringify(JSON.parse(b64d(arg)), null, 2);
  } catch (e) { text = `// could not read the map in the link: ${e.message}\n` + text; }
  DOC = { name: 'Draw', files: {}, interventions: [] };
  app().innerHTML = `<div class="draw">
    <section class="editor">
      <nav class="crumbs"><a href="#/">Index</a><span>/</span>Draw</nav>
      <div class="title"><h1>Draw a harness</h1></div>
      <p class="sub">Write a map in JSON; it draws as you type. The format is on <a href="#/howto">How to</a>; agents can read <a href="draw.md">draw.md</a>.</p>
      <div class="toolbar">
        <select class="ex"><option value="">Start from…</option>${Object.keys(EXAMPLES).map(k => `<option value="ex:${k}">example: ${esc(EXAMPLES[k].name)}</option>`).join('')}
          ${INDEX.entries.map(e => `<option value="id:${e.id}">entry: ${esc(e.name)}</option>`).join('')}</select>
        <div class="zoom"><button data-a="link">Copy link</button><button data-a="svg">Download SVG</button></div>
      </div>
      <textarea spellcheck="false"></textarea>
      <div class="msgs"></div>
    </section>
    <section class="stage"><div class="canvas"><svg xmlns="${NS}"></svg></div><aside class="panel drawpanel"></aside></section>
  </div>`;
  const ta = app().querySelector('textarea'), svg = app().querySelector('.canvas svg'), msgs = app().querySelector('.msgs');
  ta.value = text;
  let current = null;
  const update = () => {
    let m; try { m = JSON.parse(ta.value.replace(/^\s*\/\/.*$/gm, '')); } catch (e) { msgs.innerHTML = `<div class="err">JSON: ${esc(e.message)}</div>`; return; }
    let r; try { r = renderMap(m, svg); } catch (e) { r = { errors: [e.message], warns: [] }; }
    msgs.innerHTML = r.errors.map(e => `<div class="err">${esc(e)}</div>`).join('') + r.warns.map(w => `<div class="warn">${esc(w)}</div>`).join('');
    if (!r.errors.length) { current = m; svg.removeAttribute('height'); svg.style.maxWidth = (+svg.getAttribute('width') * 1.4) + 'px'; svg.setAttribute('width', '100%'); }
    drawPanelInfo(null);
  };
  let t; ta.addEventListener('input', () => { clearTimeout(t); t = setTimeout(update, 250); });
  app().querySelector('.ex').onchange = async ev => {
    const v = ev.target.value; if (!v) return;
    if (v.startsWith('ex:')) ta.value = JSON.stringify(EXAMPLES[v.slice(3)], null, 2);
    else { const d = await json(`data/${v.slice(3)}.json`); ta.value = JSON.stringify(stripEntry(d), null, 2); }
    ev.target.value = ''; update();
  };
  app().querySelector('[data-a=link]').onclick = ev => {
    if (!current) return;
    const url = location.href.split('#')[0] + '#/draw/' + b64e(JSON.stringify(current));
    history.replaceState(null, '', url); navigator.clipboard && navigator.clipboard.writeText(url);
    ev.target.textContent = 'Copied'; setTimeout(() => ev.target.textContent = 'Copy link', 1200);
  };
  app().querySelector('[data-a=svg]').onclick = () => {
    if (!current) return;
    const c = svg.cloneNode(true); c.querySelectorAll('.hit,.sel').forEach(n => { n.classList.remove('hit', 'sel'); n.removeAttribute('data-hit'); });
    const vb = c.getAttribute('viewBox').split(' '); c.setAttribute('width', vb[2]); c.setAttribute('height', vb[3]); c.removeAttribute('style');
    c.setAttribute('font-family', 'Geist, Inter, system-ui, sans-serif');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(c)], { type: 'image/svg+xml' }));
    a.download = ((current.name || 'harness').replace(/[^\w-]+/g, '-').toLowerCase()) + '.svg'; a.click();
  };
  svg.addEventListener('click', ev => {
    const h = ev.target.closest('.hit'); svg.querySelectorAll('.sel').forEach(n => n.classList.remove('sel'));
    if (h) h.classList.add('sel'); drawPanelInfo(h ? JSON.parse(h.dataset.hit) : null);
  });
  update();
}
// an entry's data as a plain map (drops Mouseion-only fields)
function stripEntry(d) {
  const drop = new Set(['file', 'source']);
  const clean = n => Array.isArray(n) ? n.map(clean) : n && typeof n === 'object'
    ? Object.fromEntries(Object.entries(n).filter(([k, v]) => !drop.has(k) && v !== null && !(k === 'J' && !Object.keys(v).length) && !(k === 'caps' && !v.length) && !(k === 'stop' && v === 'none') && !(k === 'tools' && v === 0)).map(([k, v]) => [k, clean(v)]))
    : n;
  return { name: d.name, lineage: d.notation || undefined, cycle: d.cycle || undefined, tree: clean(d.tree) };
}
function drawPanelInfo(h) {
  const el_ = app().querySelector('.drawpanel'); if (!el_) return;
  if (!h) { el_.innerHTML = `<div class="sub">Click a part of the drawing to see what the map says about it.</div>`; return; }
  const u = h.u != null ? UNITS[h.u] : null;
  const title = u ? (u.title || (u.kind === 'agent' ? 'the agent' : 'the model call')) : (h.title || '');
  if (h.part === 'junction') {
    const fams = Object.keys((u.J || {})[h.j] || {}).filter(f => !h.f || f === h.f);
    const notes = (u.notes || {})[h.j] || [];
    el_.innerHTML = `<h2>${esc(title)}</h2><h3>${JUNCTIONS[h.j][0]}</h3><div class="sub">${esc(JUNCTIONS[h.j][1])}</div>` +
      (fams.length ? fams.map(f => `<div class="row">${famPill(f)} ${esc((notes.find(n => n[0] === f) || [])[1] || (FAMILIES[f] || [])[2] || '')}</div>`).join('') : '<div class="sub">Nothing steps in here.</div>');
  } else if (u) {
    const shown = Object.fromEntries(Object.entries(u).filter(([k]) => !['J', 'notes', 'curators'].includes(k)));
    el_.innerHTML = `<h2>${esc(title)}</h2><pre>${esc(JSON.stringify(shown, null, 2))}</pre>`;
  } else el_.innerHTML = `<h2>${esc(title)}</h2><div class="sub">${h.part === 'code' ? 'A program step: code, no model call.' : 'A program step that hosts another lineage.'}</div>`;
}

// ---------- How to
function howtoPage() {
  const capRows = Object.entries(CAPI).map(([c, i]) => `<tr><td>${svgIcon(i, 16)}</td><td><code>${esc(c)}</code></td></tr>`).join('');
  const famRows = Object.entries(FAMILIES).map(([k, F]) => `<tr><td>${svgIcon(FI[k], 16, 'amber')}</td><td><code>${k}</code></td><td>${esc(F[2])}</td></tr>`).join('');
  const ex = k => `<figure class="ex-fig"><div class="ex-art" data-ex="${k}"></div><figcaption><span>${esc(EXAMPLES[k].name)}</span><a href="#/draw/${b64e(JSON.stringify(EXAMPLES[k]))}">Open in Draw →</a></figcaption></figure>`;
  app().innerHTML = `<article class="howto wrap">
    <nav class="crumbs"><a href="#/">Index</a><span>/</span>How to</nav>
    <div class="eyebrow"><i class="dot"></i>How to draw a harness</div>
    <h1>One grammar for any harness, written as a small JSON map.</h1>
    <p class="lede">You don't need Fausth or Mouseion's files. Describe a harness as a <b>map</b> (its models, their tools, where the harness steps in, and the program around them), paste it into <a href="#/draw">Draw</a>, and you get the same drawing as every entry here, as a link or an SVG.</p>

    <section class="agentbox">
      <h2>Give this to an agent</h2>
      <p>Agents read the spec as plain text at <a href="draw.md"><code>draw.md</code></a>. Paste this into your agent:</p>
      <pre class="copy">Read https://crasyk.github.io/mouseion/draw.md. Then study the harness in this repository (or the one I describe) and write a Mouseion map of it as JSON. Check every claim against the code: name the hook or line for each amber chip. Give me the map and the Draw link.</pre>
    </section>

    <h2>1 · Read the drawing</h2>
    <div class="two">${ex('agent')}<div>
      <p><b>The model</b> is the black pill. Its <b>ring</b> is the <i>in</i> junction: whatever runs before each request (compaction, injected context).</p>
      <p><b>The arrows</b> ⇌ are request and result. The triangle on the top arrow is <i>reply</i> (after the model answers); the one on the bottom arrow is <i>result</i> (after a tool ran).</p>
      <p><b>The white box</b> holds the tools, one icon per capability. Its ring is the <i>call</i> junction (checks before a tool runs).</p>
      <p><b>The bar</b> before the end disc is the <i>end</i> junction: solid if it can keep the model going, dotted if it acts without blocking.</p>
      <p><b>Amber</b> means the harness steps in; grey or dashed means nothing is there. The round amber chips say what kind of step it is (the families below). <b>Blue badges</b>: prompt size, schema size, tool count, step cap.</p>
    </div></div>

    <h2>2 · Write a map</h2>
    <pre>{
  "name": "My agent",            // shown in Draw
  "lineage": "Agent",            // optional label: Workflow, Agent, Workflow(Agent), …
  "cycle": false,                // optional: the whole sequence loops forever (an event loop)
  "tree": { …a unit or a node… }
}</pre>
    <p><b>Units</b> are the things that run:</p>
    <table class="ref"><tr><th>field</th><th>meaning</th></tr>
      <tr><td><code>kind</code></td><td><code>agent</code> (a model with tools), <code>call</code> (a model call without tools), <code>code</code> (a program step)</td></tr>
      <tr><td><code>title</code></td><td>its name; needed inside systems and for loops</td></tr>
      <tr><td><code>caps</code></td><td>capabilities of its tools (list below), one icon each</td></tr>
      <tr><td><code>tools</code></td><td>how many tools (defaults to the number of caps)</td></tr>
      <tr><td><code>prompt</code>, <code>schema</code></td><td>sizes as short labels, e.g. <code>"6.2k"</code> (system prompt chars, tool-schema bytes)</td></tr>
      <tr><td><code>cap</code></td><td>a step limit, if there is one</td></tr>
      <tr><td><code>J</code></td><td>where the harness steps in: <code>{"in": {"squeeze": "what it does"}, "reply": …, "call": …, "result": …, "end": …}</code>. Values may be a note (shown on click), a count, or just a list of families.</td></tr>
      <tr><td><code>stop</code></td><td><code>block</code> (it can keep the model going), <code>non</code> (acts at the end without blocking) or <code>none</code></td></tr>
      <tr><td><code>curators</code></td><td>tool-less model calls the host makes at a junction of this agent: <code>{"in": [units], "call": […], "end": […], "result": […]}</code></td></tr>
    </table>
    <p><b>Nodes</b> arrange units into a program:</p>
    <table class="ref"><tr><th>node</th><th>meaning</th></tr>
      <tr><td><code>{"seq": [a, b, c], "loops": [{"from": "c", "to": "a"}]}</code></td><td>in order; a loop runs back by title (optionally <code>"via": unit</code>)</td></tr>
      <tr><td><code>{"fork": [a, b]}</code></td><td>the program picks one branch</td></tr>
      <tr><td><code>{"exchange": [a, b]}</code></td><td>two units hand work back and forth</td></tr>
      <tr><td><code>{"column": [a, b]}</code></td><td>stacked alternatives, no arrows</td></tr>
      <tr><td><code>{"membrane": "name", "body": node, "loop": true}</code></td><td>a program step that hosts another lineage (green)</td></tr>
      <tr><td><code>{"group": node, "n": "5"}</code></td><td>runs in parallel ×n (stacked cards)</td></tr>
      <tr><td><code>{"caller": agent, "sub": node}</code></td><td>an agent that starts the sub-units with a tool (an agentic system): brief down, result up</td></tr>
    </table>
    <div class="two">${ex('workflow')}${ex('system')}</div>

    <h2>3 · The vocabulary</h2>
    <div class="two"><div><h3>Hook families (amber chips)</h3><table class="ref vocab">${famRows}</table></div>
    <div><h3>Capabilities (tool icons)</h3><table class="ref vocab">${capRows}</table>
    <h3>Junctions</h3><table class="ref">${Object.entries(JUNCTIONS).map(([k, v]) => `<tr><td><code>${k}</code></td><td>${esc(v[1])}</td></tr>`).join('')}</table></div></div>

    <h2>4 · Share it</h2>
    <p>In Draw, <b>Copy link</b> puts the whole map into the URL (<code>#/draw/&lt;base64url of the JSON&gt;</code>), and <b>Download SVG</b> saves the drawing. A map in a public JSON file opens with <code>#/draw?src=&lt;url&gt;</code>. Every Mouseion entry can be loaded in Draw as a starting point.</p>
  </article>`;
  app().querySelectorAll('.ex-art').forEach(d => { const svg = el('svg', { xmlns: NS }); d.appendChild(svg); renderMap(EXAMPLES[d.dataset.ex], svg); svg.removeAttribute('width'); svg.removeAttribute('height'); svg.querySelectorAll('.hit').forEach(n => n.classList.remove('hit')); });
}
