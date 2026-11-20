const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

async function api(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (a, b) => b ? Math.round(100 * a / b) : 0;

/* ---------- minimal markdown ---------- */
function md(src) {
  const lines = String(src).split("\n");
  const out = [];
  let i = 0;
  const inline = t => esc(t)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\[([^\]]+)\]\([^)\s]+\)/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");

  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (/^\|/.test(l.trim())) {
      const rows = [];
      while (i < lines.length && /^\|/.test(lines[i].trim())) { rows.push(lines[i].trim()); i++; }
      const cells = r => r.replace(/^\||\|$/g, "").split("|").map(c => inline(c.trim()));
      const body = rows.filter(r => !/^\|[\s:\-|]+\|$/.test(r));
      if (body.length) {
        out.push('<div class="tbl"><table><thead><tr>' + cells(body[0]).map(c => `<th>${c}</th>`).join("") + "</tr></thead><tbody>"
          + body.slice(1).map(r => "<tr>" + cells(r).map(c => `<td>${c}</td>`).join("") + "</tr>").join("")
          + "</tbody></table></div>");
      }
      continue;
    }
    let m;
    if ((m = l.match(/^(#{1,6})\s+(.*)$/))) { const n = Math.min(m[1].length + 1, 4); out.push(`<h${n}>${inline(m[2])}</h${n}>`); i++; continue; }
    if (/^(\s*)[-*]\s+/.test(l)) {
      const items = [];
      while (i < lines.length && /^(\s*)[-*]\s+/.test(lines[i])) { items.push(lines[i].replace(/^(\s*)[-*]\s+/, "")); i++; }
      out.push("<ul>" + items.map(t => `<li>${inline(t)}</li>`).join("") + "</ul>");
      continue;
    }
    if (/^---+$/.test(l.trim())) { out.push("<hr>"); i++; continue; }
    out.push(`<p>${inline(l)}</p>`); i++;
  }
  return out.join("\n");
}

/* ---------- navigation ---------- */
document.addEventListener("click", e => {
  const b = e.target.closest("[data-view]");
  if (!b) return;
  $$("#nav button").forEach(x => x.classList.toggle("on", x.dataset.view === b.dataset.view));
  $$(".view").forEach(v => v.classList.toggle("on", v.id === `view-${b.dataset.view}`));
  history.replaceState(null, "", `#${b.dataset.view}`);
  window.scrollTo({ top: 0 });
});

/* ---------- shared bits ---------- */
function bars(el, rows) {
  const max = Math.max(...rows.map(r => r.value), 1);
  el.innerHTML = rows.map(r => `
    <div class="bar-row">
      <span class="name" title="${esc(r.label)}">${esc(r.label)}</span>
      <span class="track"><span class="fill" style="width:${r.value === 0 ? 0 : Math.max(2, 100 * r.value / max)}%"></span></span>
      <span class="val">${esc(r.note ?? r.value)}</span>
    </div>`).join("");
}

const drawer = $("#drawer"), mask = $("#mask");
function openDrawer(html) {
  $("#drawer-body").innerHTML = html;
  drawer.classList.add("on"); mask.classList.add("on");
  drawer.scrollTop = 0;
}
function closeDrawer() { drawer.classList.remove("on"); mask.classList.remove("on"); }
$("#drawer-close").onclick = closeDrawer;
mask.onclick = closeDrawer;
document.addEventListener("keydown", e => { if (e.key === "Escape") closeDrawer(); });

/* ---------- overview ---------- */
let OVERVIEW = null;
async function loadOverview() {
  OVERVIEW = await api("/api/overview");
  const o = OVERVIEW;
  const ev = o.eval || {}, rt = o.retrieval || {}, rh = o.retrieval_hard || {};
  const jg = o.eval_judgeable || { frozen: [0, 0], system: [0, 0] };
  const rv = x => x ? pct(...x) : 0;
  const rn = x => x ? `${x[0]}/${x[1]}` : "未找到";
  const rp = x => x ? `${pct(...x)}%` : "未找到";
  $("#stats").innerHTML = [
    [o.papers, "篇获奖论文", "全部通过卡片核验"],
    [o.chunks.toLocaleString(), "个知识块", `平均 ${o.avg_chunk_chars} 字`],
    [`${Math.round(o.page_coverage * 100)}%`, "块级页码覆盖", "引用可回查"],
    [`${jg.frozen[0]}/${jg.frozen[1]}`, "冻结题可判", "其余为语料缺口"],
  ].map(([num, lab, note]) => `
    <div class="stat"><div class="num">${num}</div><div class="lab">${lab} · ${note}</div></div>`).join("");

  bars($("#cat-bars"), Object.entries(o.categories).map(([k, v]) => ({ label: k, value: v, note: `${v} 篇` })));
  bars($("#fam-bars"), Object.entries(o.families).slice(0, 10).map(([k, v]) => ({ label: k, value: v, note: String(v) })));
  bars($("#eval-bars"), [
    { label: "A 类要点 · 人工基线", value: rv(ev.a), note: rp(ev.a) },
    { label: "B 类定位 · 人工基线", value: rv(ev.b), note: rn(ev.b) },
    { label: "出处命中 · 人工基线", value: rv(ev.cite), note: rp(ev.cite) },
    { label: "编造 · 人工基线", value: ev.fabricated ?? 0, note: ev.fabricated == null ? "未找到" : String(ev.fabricated) },
  ]);
  bars($("#retr-bars"), ["bm25", "dense", "fuse", "rerank"].map(m => ({
    label: { bm25: "BM25", dense: "bge-m3", fuse: "RRF 融合", rerank: "融合 + 重排" }[m],
    value: rv(rh[m]), note: rn(rh[m]),
  })));
  $("#eval-note").textContent = o.eval_source || "";
  bars($("#size-bars"), [
    { label: "年份跨度", value: 6, note: Object.keys(o.years).join(" / ") },
    { label: "题型", value: Object.keys(o.categories).length, note: `${Object.keys(o.categories).length} 类` },
    { label: "检索评测题", value: (rt.queries ?? 0) + (rh.queries ?? 0),
      note: rt.queries != null && rh.queries != null ? `${rt.queries}+${rh.queries} 题` : "未找到" },
  ]);
}

/* ---------- topics ---------- */
async function loadTopics() {
  if (!OVERVIEW) await loadOverview();
  const cats = Object.keys(OVERVIEW.categories);
  $("#topic-chips").innerHTML = cats.map((c, i) =>
    `<button class="chip ${i === 0 ? "on" : ""}" data-cat="${esc(c)}">${esc(c)} <span style="opacity:.55">${OVERVIEW.categories[c]}</span></button>`).join("");
  $("#topic-chips").onclick = e => {
    const b = e.target.closest(".chip"); if (!b) return;
    $$("#topic-chips .chip").forEach(x => x.classList.toggle("on", x === b));
    showTopic(b.dataset.cat);
  };
  showTopic(cats[0]);
}

async function showTopic(cat) {
  const d = await api(`/api/aggregate?category=${encodeURIComponent(cat)}`);
  const plist = d.papers.map(p => `<div class="row" data-paper="${esc(p.id)}">
      <span class="pid">${esc(p.id)}</span><span>${esc(p.title)}</span></div>`).join("");
  const pack = arr => arr.slice(0, 10).map(x => ({ label: x.name, value: x.papers.length, note: `${x.papers.length} 篇` }));

  let table = "";
  for (const [no, rows] of Object.entries(d.by_problem)) {
    table += `<h3 class="sub-h">问题 ${no}</h3><table class="tbl">
      <thead><tr><th style="width:140px">论文</th><th style="width:250px">问题</th><th>模型</th><th>算法</th></tr></thead><tbody>
      ${rows.map(r => `<tr><td class="mono"><a href="javascript:void 0" data-paper="${esc(r.id)}">${esc(r.id)}</a></td>
        <td>${esc(r.question)}</td><td>${esc(r.models.join("、")) || "—"}</td><td>${esc(r.algorithms.join("、")) || "—"}</td></tr>`).join("")}
      </tbody></table>`;
  }

  $("#topic-body").innerHTML = `
    <div class="card"><h3>命中论文</h3><div class="rows" id="topic-papers">${plist || `<div class="empty">该题型当前 0 篇：语料缺口，不是筛选失败</div>`}</div></div>
    <div class="grid cols-3" style="margin-top:18px">
      <div class="card"><h3>模型族</h3><div class="bars" id="t-fam"></div></div>
      <div class="card"><h3>模型</h3><div class="bars" id="t-mod"></div></div>
      <div class="card"><h3>算法</h3><div class="bars" id="t-alg"></div></div>
    </div>
    <div class="card" style="margin-top:18px"><h3>交叉方法（非模型族）</h3><div class="bars" id="t-tech"></div></div>
    <div class="card" style="margin-top:18px">${table}</div>`;
  bars($("#t-fam"), pack(d.families));
  bars($("#t-mod"), pack(d.models));
  bars($("#t-alg"), pack(d.algorithms));
  bars($("#t-tech"), pack(d.techniques || []));
}

/* ---------- papers ---------- */
let PAPERS = [];
async function loadPapers() {
  if (!OVERVIEW) await loadOverview();
  PAPERS = await api("/api/papers");
  $("#paper-year").innerHTML = `<option value="">全部年份</option>` +
    Object.keys(OVERVIEW.years).map(y => `<option value="${y}">${y}</option>`).join("");
  $("#paper-cat").innerHTML = `<option value="">全部题型</option>` +
    Object.keys(OVERVIEW.categories).map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
  renderPapers();

  $("#paper-q").oninput = renderPapers;
  $("#paper-year").onchange = renderPapers;
  $("#paper-cat").onchange = renderPapers;
}

function renderPapers() {
  const q = $("#paper-q").value.trim().toLowerCase();
  const y = $("#paper-year").value;
  const c = $("#paper-cat").value;
  const rows = PAPERS.filter(p => (!y || String(p.year) === y) && (!c || p.category === c)
    && (!q || (p.id + p.paper_title + p.problem_title).toLowerCase().includes(q)));
  $("#paper-count").textContent = `${rows.length} 篇`;
  $("#paper-list").innerHTML = rows.map(p => `
    <div class="pcard" data-paper="${esc(p.id)}">
      <div class="pid">${esc(p.id)}</div>
      <div class="pt">${esc(p.paper_title || p.problem_title)}</div>
      <div class="pq">${esc(p.problem_title)} · ${p.n_sub} 问</div>
      <div class="tags"><span class="tag cat">${esc(p.category)}</span>${p.families.slice(0, 2).map(f => `<span class="tag">${esc(f)}</span>`).join("")}</div>
    </div>`).join("") || `<div class="empty">没有命中论文</div>`;
}

document.addEventListener("click", async e => {
  const t = e.target.closest("[data-paper]");
  if (!t) return;
  e.preventDefault();
  const id = t.dataset.paper;
  openDrawer(`<div class="empty"><span class="spinner"></span> 正在读取 ${esc(id)}</div>`);
  let d;
  try { d = await api(`/api/paper/${encodeURIComponent(id)}`); }
  catch (err) { $("#drawer-body").innerHTML = `<div class="empty">读取失败：${esc(err.message)}</div>`; return; }
  const c = d.card;
  const sp = c.subproblems || [];
  $("#drawer-body").innerHTML = `
    <div class="d-kicker">${esc(c.id)} · ${esc(c.category)}</div>
    <h2 class="d-title">${esc(c.paper_title || c.problem_title)}</h2>
    <p class="d-meta">${esc(c.problem_title)} ｜ 获奖等级：${esc(c.award || "未标注（PDF 无，不可筛选）")}</p>
    <div class="chips">${(c.families || []).map(f => `<span class="tag">${esc(f)}</span>`).join("")}${(c.techniques || []).map(t => `<span class="tag tech">${esc(t)}</span>`).join("")}</div>
    <div class="d-block"><h3>子问题拆分</h3><table class="tbl">
      <thead><tr><th style="width:40px">#</th><th>问题</th><th>模型</th><th>算法</th></tr></thead><tbody>
      ${sp.map(s => `<tr><td class="mono">${esc(s.no)}</td><td>${esc(s.question)}</td>
        <td>${esc((s.models || []).join("、")) || "—"}</td><td>${esc((s.algorithms || []).join("、")) || "—"}</td></tr>`).join("")}
    </tbody></table></div>
    <div class="d-block"><h3>摘要</h3><p class="d-abstract">${esc(c.abstract || "（无）")}</p></div>
    ${d.sections.map(s => `<div class="d-block"><h3>${esc(s.heading)}${s.page ? ` · ${esc(s.page)}` : ""}</h3>
      <div class="d-body">${esc(s.body)}</div></div>`).join("")}
    ${d.sections.length ? "" : `<div class="d-block"><h3>模型建立章节</h3><div class="empty">未匹配到该章节标题，请到“跨论文检索”用关键词查找。</div></div>`}`;
});

/* ---------- search ---------- */
const TERM_STYLE = "background:#fff0b3;border-radius:3px;padding:0 1px";
function highlight(text, q) {
  let h = esc(text);
  const qn = String(q).replace(/[\s，。？！?、,.：:；;“”"'（）()]/g, "");
  const cands = new Set();
  for (let L = Math.min(qn.length, 16); L >= 3; L--) {
    for (let i = 0; i + L <= qn.length; i++) {
      const s = qn.slice(i, i + L);
      if (text.includes(s)) cands.add(s);
    }
    if (cands.size >= 4) break;
  }
  const list = [...cands].sort((a, b) => b.length - a.length);
  if (!list.length) return h;
  const re = new RegExp(list.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "g");
  return h.replace(re, m => `<mark style="${TERM_STYLE}">${m}</mark>`);
}

async function runSearch() {
  const q = $("#sq").value.trim();
  if (!q) return;
  const mode = $("#smode").value, pp = $("#spp").checked, k = $("#sk").value;
  $("#search-meta").innerHTML = `<span class="spinner"></span> 检索中${mode !== "bm25" ? "，首次需加载模型" : ""}…`;
  $("#search-results").innerHTML = "";
  try {
    const t0 = performance.now();
    const d = await api(`/api/search?q=${encodeURIComponent(q)}&mode=${mode}&per_paper=${pp}&k=${k}`);
    const ms = Math.round(performance.now() - t0);
    $("#search-meta").textContent = `${d.results.length} 条结果 · ${ms} ms · ${d.mode}${d.per_paper ? " · 已按论文去重" : ""}`;
    $("#search-results").innerHTML = d.results.map((r, i) => `
      <div class="result">
        <div class="meta">
          <span class="idx">${i + 1}</span>
          <span class="pid" data-paper="${esc(r.paper)}">${esc(r.paper)}</span>
          <span class="sec">${esc(r.section)}</span>
          ${r.page ? `<span class="pg">p.${esc(r.page)}</span>` : ""}
        </div>
        <div class="txt">${highlight(r.text, q)}</div>
      </div>`).join("") || `<div class="empty">没有结果</div>`;
  } catch (e) {
    $("#search-meta").textContent = "";
    $("#search-results").innerHTML = `<div class="empty">检索失败：${esc(e.message)}</div>`;
  }
}
$("#go").onclick = runSearch;
$("#sq").addEventListener("keydown", e => { if (e.key === "Enter") runSearch(); });

/* ---------- ask ---------- */
async function runAsk() {
  const q = $("#aq").value.trim();
  if (!q) return;
  const route = $("#aroute").value;
  $("#ask-meta").innerHTML = `<span class="spinner"></span> 生成中，首次调用可能要十几秒…`;
  $("#ask-out").innerHTML = "";
  try {
    const r = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: q, route }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || `${r.status}`);
    const llm = d.llm || {};
    $("#ask-meta").textContent = `${d.route.label} · ${llm.model} · ${Math.round(d.total_ms)} ms`
      + (d.note ? ` · ${d.note}` : "");
    const cites = (d.citations || []).map(c =>
      `<button class="cite" data-paper="${esc(c.paper)}">${esc(c.paper)}`
      + `${c.section ? " §" + esc(c.section) : ""}${c.page ? " p." + c.page : ""}</button>`).join("");
    const bad = (d.unknown_papers || []).length
      ? `<p class="warn">答案引用了材料外的论文：${esc(d.unknown_papers.join("、"))}</p>` : "";
    const ev = (d.evidence || []).map(e =>
      `<div class="ev-row"><span class="ev-ref">${esc(e.ref)}</span><p>${esc(e.text)}</p></div>`).join("");
    $("#ask-out").innerHTML = md(d.answer) + bad
      + (cites ? `<div class="cites">${cites}</div>` : "")
      + (ev ? `<details class="ev"><summary>查看 ${d.evidence.length} 条证据</summary>${ev}</details>` : "");
  } catch (e) {
    $("#ask-meta").textContent = "";
    $("#ask-out").innerHTML = `<div class="empty">回答失败：${esc(e.message)}</div>
      <div class="empty">若提示缺少 KB_LLM_*，请在启动服务的终端里配置后重启。</div>`;
  }
}
$("#aask").onclick = runAsk;
$("#aq").addEventListener("keydown", e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) runAsk(); });
document.querySelectorAll(".ask-ex button").forEach(b => {
  b.onclick = () => { $("#aq").value = b.dataset.q; runAsk(); };
});

/* ---------- answers ---------- */
async function loadAnswers() {
  const items = await api("/api/answers");
  $("#qa-list").innerHTML = items.map((it, i) =>
    `<div class="qitem ${i === 0 ? "on" : ""}" data-i="${i}">${esc(it.title)}</div>`).join("");
  $("#qa-list").onclick = e => {
    const t = e.target.closest(".qitem"); if (!t) return;
    $$("#qa-list .qitem").forEach(x => x.classList.toggle("on", x === t));
    $("#qa-body").innerHTML = md(items[+t.dataset.i].body);
  };
  $("#qa-body").innerHTML = md(items[0].body);
}

/* ---------- boot ---------- */
(async function boot() {
  await loadOverview();
  await loadTopics();
  await loadPapers();
  loadAnswers();
  const v = location.hash.replace("#", "");
  if (v && $(`#view-${v}`)) $(`#nav button[data-view="${v}"]`).click();
})();
