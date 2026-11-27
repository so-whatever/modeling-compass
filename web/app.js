const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const IS_STATIC = Boolean(window.KB_STATIC && window.KBEngine);

async function api(path, opts) {
  if (IS_STATIC) return window.KBEngine.handle(path, opts);
  const r = await fetch(path, opts);
  const text = await r.text();
  let data = null;
  try { data = JSON.parse(text); } catch (_) {}
  if (!r.ok) throw new Error((data && data.error) || `${r.status} ${text}`);
  return data;
}

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (a, b) => b ? Math.round(100 * a / b) : 0;

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("on");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("on"), 2200);
}

async function copyText(text, okMsg = "已复制到剪贴板") {
  try {
    await navigator.clipboard.writeText(text);
    toast(okMsg);
  } catch (_) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    toast(okMsg);
  }
}

function downloadFile(filename, content) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  toast(`已导出 ${filename}`);
}

/* ---------- 破题方案分享链接（UTF-8 + base64url，只走 URL hash） ---------- */
const SHARE_TEXT_LIMIT = 3000;

function base64urlEncode(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64urlDecode(token) {
  const pad = token.length % 4 ? "=".repeat(4 - (token.length % 4)) : "";
  const bin = atob(token.replace(/-/g, "+").replace(/_/g, "/") + pad);
  const bytes = Uint8Array.from(bin, c => c.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

function buildShareHash() {
  const payload = {
    t: $("#bp-text").value.trim().slice(0, SHARE_TEXT_LIMIT),
    c: $("#bp-cat").value || "",
    r: $$("#bp-traits .chip.on").map(b => b.dataset.trait),
  };
  return `#blueprint?d=${base64urlEncode(JSON.stringify(payload))}`;
}

function readSharePayload(hash) {
  const m = /^#blueprint\?[^#]*\bd=([A-Za-z0-9_-]+)/.exec(hash || "");
  if (!m) return null;
  try {
    const data = JSON.parse(base64urlDecode(m[1]));
    return data && typeof data.t === "string" && data.t.trim() ? data : null;
  } catch (_) {
    return null;
  }
}

/* ---------- LaTeX / OCR 残留清洗与可读化 + 行内引用胶囊渲染 ---------- */
const LATEX_SYMBOLS = [
  [/\\(?:leq|le)\b/g, "≤"], [/\\(?:geq|ge)\b/g, "≥"], [/\\(?:neq|ne)\b/g, "≠"], [/\\approx\b/g, "≈"],
  [/\\times\b/g, "×"], [/\\cdot\b/g, "·"], [/\\pm\b/g, "±"], [/\\infty\b/g, "∞"],
  [/\\alpha\b/g, "α"], [/\\beta\b/g, "β"], [/\\gamma\b/g, "γ"], [/\\delta\b/g, "δ"], [/\\Delta\b/g, "Δ"],
  [/\\(?:varepsilon|epsilon)\b/g, "ε"], [/\\lambda\b/g, "λ"], [/\\mu\b/g, "μ"], [/\\sigma\b/g, "σ"],
  [/\\theta\b/g, "θ"], [/\\omega\b/g, "ω"], [/\\pi\b/g, "π"], [/\\rho\b/g, "ρ"], [/\\eta\b/g, "η"],
  [/\\sum\b/g, "Σ"], [/\\sim\b/g, "~"], [/\\circ\b/g, "°"], [/\\%/g, "%"],
  [/\\(?:rightarrow|to)\b/g, "→"], [/\\Rightarrow\b/g, "⇒"], [/\\leftarrow\b/g, "←"],
  [/\\bullet\b/g, "•"], [/\\blacktriangleright\b/g, "▶"], [/\\diamondsuit\b/g, "◇"], [/\\star\b/g, "☆"],
  [/\\(?:in)\b/g, "∈"], [/\\forall\b/g, "∀"], [/\\exists\b/g, "∃"], [/\\(?:cdots|ldots|dots)\b/g, "…"],
  [/\\(?:nsucc|succ|triangleright|rhd)\b/g, "▸"], [/\\prime\b/g, "′"], [/\\checkmark\b/g, "✓"],
];

function cleanLatex(raw) {
  let s = String(raw)
    .replace(/\\(?:mathrm|mathbf|mathit|boldsymbol|text|textbf|operatorname|mathcal|mathbb)\s*\{([^}]*)\}/g, "$1")
    .replace(/\\(?:mathrm|mathbf|mathit|boldsymbol|mathcal|mathbb)\s+(\S)/g, "$1")
    .replace(/\\(?:left|right|bigl|bigr|Bigl|Bigr|big|Big|displaystyle|quad|qquad|,|;|!)/g, " ")
    .replace(/\\(?:begin|end)\s*\{?[a-z*]*\}?/g, " ");
  for (const [re, ch] of LATEX_SYMBOLS) s = s.replace(re, ch);
  return s
    .replace(/\\frac\s*\{([^}]*)\}\s*\{([^}]*)\}/g, "($1)/($2)")
    .replace(/\^\s*\{([^}]*)\}/g, "^$1").replace(/_\s*\{([^}]*)\}/g, "_$1")
    .replace(/\\[a-zA-Z]+/g, " ")
    .replace(/[{}]/g, "")
    .replace(/(?<=[\d.])\s+(?=[\d.%])/g, "")
    .replace(/\s*\^\s*(?=′)/g, "")
    .replace(/\s*\^\s*/g, "^").replace(/\s*_\s*/g, "_")
    .replace(/\^(?=\s|$)/g, "")
    .replace(/′\s*′/g, "″")
    .replace(/\s+/g, " ")
    .trim();
}

/** 解析器残留的 HTML 表格、Markdown 标题、图片标记 → 可读纯文本 */
function cleanParsedText(raw) {
  return String(raw ?? "")
    .replace(/<\/t[dh]>\s*/gi, " | ")
    .replace(/<\/tr>\s*/gi, "\n")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<\/?(?:table|thead|tbody|tr|td|th|html|body|div|span|p)[^>]*>/gi, "")
    .replace(/<\/?[a-z][^>\n]*$/i, "")
    .replace(/^\s*#{1,6}\s+/gm, "▌ ")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\\\\/g, " ")
    .replace(/\\(?=\s)/g, "");
}

const MATH_RE = /\$\$([^$]+)\$\$|\$([^$\n]{1,160})\$/g;
const BARE_LATEX_RE = /\\[a-zA-Z]+(?:\s*\{[^}]*\})?/g;

/** 纯文本版清洗（用于标题、按钮文字等不需要富文本的位置） */
function plainText(raw) {
  return cleanParsedText(raw)
    .replace(MATH_RE, (_, d1, d2) => cleanLatex(d1 || d2 || ""))
    .replace(BARE_LATEX_RE, m => cleanLatex(m))
    .replace(/\s+/g, " ")
    .trim();
}

function formatRichText(text) {
  // 先把 [2020-B-1385 §5.2 p.9] 引用与 $...$ 公式放进占位符，再整体转义，避免互相破坏
  const slots = [];
  const put = html => { slots.push(html); return `\u0000S${slots.length - 1}\u0000`; };
  let s = cleanParsedText(text);
  s = s.replace(/\[((?:20\d{2})-[A-E]-\d{3,4})([^\]]*)\]/g, (_, pid, tail) => {
    const secMatch = tail.match(/§\s*([^｜|]+?)(?=\s*p\.|\s*$)/);
    const pgMatch = tail.match(/p\.\s*(\d+)/);
    const sec = secMatch ? secMatch[1].trim() : "";
    const pg = pgMatch ? pgMatch[1] : "";
    return put(`<button type="button" class="cite-inline" data-paper="${pid}" data-sec="${esc(sec)}" data-page="${pg}">[${pid}${esc(plainText(tail) ? " " + plainText(tail) : "")}]</button>`);
  });
  s = s.replace(MATH_RE, (_, d1, d2) => put(`<span class="math-inline">${esc(cleanLatex(d1 || d2 || ""))}</span>`));
  s = s.replace(BARE_LATEX_RE, m => cleanLatex(m));
  return esc(s).replace(/\u0000S(\d+)\u0000/g, (_, i) => slots[+i] || "");
}

/* ---------- Markdown 渲染（支持表格、标题、列表、行内引用与公式美化） ---------- */
function md(src) {
  const lines = String(src ?? "").split("\n");
  const out = [];
  let i = 0;
  const inline = t => formatRichText(t)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\[([^\]<]+)\]\(([^)\s]+)\)/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, (_, code) => {
      if (/^20\d{2}-[A-E]-\d{3,4}$/.test(code.trim())) {
        const pid = code.trim();
        return `<button type="button" class="cite-inline" data-paper="${pid}">${pid}</button>`;
      }
      return `<code>${code}</code>`;
    });

  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (/^>\s*/.test(l.trim())) {
      const qrows = [];
      while (i < lines.length && /^>\s*/.test(lines[i].trim())) {
        qrows.push(lines[i].trim().replace(/^>\s*/, ""));
        i++;
      }
      out.push(`<div class="offline-banner" style="margin:10px 0"><span>${qrows.map(inline).join("<br>")}</span></div>`);
      continue;
    }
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

/* ---------- 视图切换 ---------- */
function switchView(viewName) {
  if (!$(`#view-${viewName}`)) return;
  $$("#nav button").forEach(x => x.classList.toggle("on", x.dataset.view === viewName));
  $$(".view").forEach(v => v.classList.toggle("on", v.id === `view-${viewName}`));
  history.replaceState(null, "", `#${viewName}`);
  window.scrollTo({ top: 0, behavior: "instant" });
  requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: "instant" }));
}

document.addEventListener("click", e => {
  const b = e.target.closest("[data-view]");
  if (!b) return;
  switchView(b.dataset.view);
});

/* ---------- LLM 在线配置管理（localStorage） ---------- */
const LLM_STORE_KEY = "cumcm_kb_llm_cfg_v1";
let ENV_LLM_STATUS = { env_configured: false, env_model: "" };

function getStoredLLM() {
  try {
    const raw = localStorage.getItem(LLM_STORE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (_) { return null; }
}

function activeLLMOverride() {
  const cfg = getStoredLLM();
  if (cfg && cfg.base_url && cfg.api_key && cfg.model) return cfg;
  return null;
}

function hasAnyLLM() {
  return Boolean(activeLLMOverride() || ENV_LLM_STATUS.env_configured);
}

function refreshLLMStatusBadge() {
  const local = activeLLMOverride();
  const dot = $("#llm-dot");
  const txt = $("#llm-status-text");
  if (local) {
    dot.classList.add("ok");
    txt.textContent = local.model;
  } else if (ENV_LLM_STATUS.env_configured) {
    dot.classList.add("ok");
    txt.textContent = ENV_LLM_STATUS.env_model || "已配环境变量";
  } else {
    dot.classList.remove("ok");
    txt.textContent = "离线速答 · 配模型";
  }
}

async function initLLMConfig() {
  try { ENV_LLM_STATUS = await api("/api/llm-status"); } catch (_) {}
  refreshLLMStatusBadge();

  const openModal = () => {
    const cur = getStoredLLM() || {};
    $("#cfg-base").value = cur.base_url || ENV_LLM_STATUS.env_base_url || "";
    $("#cfg-model").value = cur.model || ENV_LLM_STATUS.env_model || "";
    $("#cfg-key").value = cur.api_key || "";
    $("#llm-env-hint").textContent = IS_STATIC
      ? "线上版由浏览器直接调用你填写的接口，密钥只存在本机浏览器，不经过本站任何服务器。"
      : ENV_LLM_STATUS.env_configured
        ? `服务端环境变量已配置默认模型：${ENV_LLM_STATUS.env_model}（留空浏览器配置即可直接使用）`
        : "当前未检测到服务端 KB_LLM_* 环境变量；可在此填入任意兼容接口。";
    $("#llm-modal-mask").classList.add("on");
  };
  const closeModal = () => $("#llm-modal-mask").classList.remove("on");

  $("#open-llm-modal").onclick = openModal;
  $("#ask-cfg-btn").onclick = openModal;
  $("#llm-modal-close").onclick = closeModal;
  $("#llm-modal-mask").onclick = e => { if (e.target.id === "llm-modal-mask") closeModal(); };

  $$(".preset-row button").forEach(btn => {
    btn.onclick = () => {
      $("#cfg-base").value = btn.dataset.base || "";
      $("#cfg-model").value = btn.dataset.model || "";
      if (btn.dataset.key && !$("#cfg-key").value) $("#cfg-key").value = btn.dataset.key;
    };
  });

  $("#cfg-save").onclick = () => {
    const cfg = {
      base_url: $("#cfg-base").value.trim(),
      model: $("#cfg-model").value.trim(),
      api_key: $("#cfg-key").value.trim(),
    };
    if (!cfg.base_url || !cfg.model || !cfg.api_key) {
      toast("请填齐 Base URL、Model 与 API Key");
      return;
    }
    localStorage.setItem(LLM_STORE_KEY, JSON.stringify(cfg));
    refreshLLMStatusBadge();
    closeModal();
    toast(`已启用模型 ${cfg.model}`);
  };

  $("#cfg-clear").onclick = () => {
    localStorage.removeItem(LLM_STORE_KEY);
    $("#cfg-key").value = "";
    refreshLLMStatusBadge();
    closeModal();
    toast("已清除浏览器本地模型配置");
  };
}

/* ---------- 通用条形图 ---------- */
function bars(el, rows, onSelect = null) {
  if (!rows.length) {
    el.innerHTML = `<div class="empty" style="padding:8px 0">暂无条目</div>`;
    return;
  }
  const max = Math.max(...rows.map(r => r.value), 1);
  el.innerHTML = rows.map(r => `
    <div class="bar-row ${onSelect ? "clickable" : ""}" data-bar="${esc(r.label)}" title="${esc(onSelect ? `点击反查「${r.label}」相关获奖论文` : r.label)}">
      <span class="name">${esc(r.label)}</span>
      <span class="track"><span class="fill" style="width:${r.value === 0 ? 0 : Math.max(2, 100 * r.value / max)}%"></span></span>
      <span class="val">${esc(r.note ?? r.value)}</span>
    </div>`).join("");
  if (onSelect) {
    el.onclick = e => {
      const row = e.target.closest("[data-bar]");
      if (row) onSelect(row.dataset.bar);
    };
  }
}

/* ---------- 论文抽屉（支持全文目录切换、引用章节自动滚动、PDF 页码直跳） ---------- */
const drawer = $("#drawer"), mask = $("#mask");
function openDrawer(html) {
  $("#drawer-body").innerHTML = html;
  drawer.classList.add("on"); mask.classList.add("on");
  drawer.scrollTop = 0;
}
function closeDrawer() { drawer.classList.remove("on"); mask.classList.remove("on"); }
$("#drawer-close").onclick = closeDrawer;
mask.onclick = closeDrawer;
document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    closeDrawer();
    $("#llm-modal-mask").classList.remove("on");
  }
});

async function showPaperDrawer(id, targetSec = "", targetPage = "") {
  openDrawer(`<div class="empty"><span class="spinner"></span> 正在读取 ${esc(id)}…</div>`);
  let d;
  try { d = await api(`/api/paper/${encodeURIComponent(id)}`); }
  catch (err) { $("#drawer-body").innerHTML = `<div class="empty">读取失败：${esc(err.message)}</div>`; return; }

  const c = d.card;
  const sp = c.subproblems || [];
  const note = (c.review && c.review.notes) || "";
  const grp = `${c.year}-${c.letter}`;
  const pdfHref = d.has_pdf ? `${d.pdf_url}${targetPage ? `#page=${encodeURIComponent(targetPage)}` : ""}` : "";

  const renderSecList = (list, isAll) => {
    if (!list.length) {
      return `<div class="empty">未匹配到重点章节标题，可点击上方「展开全部正文章节」或打开 PDF 原文查看。</div>`;
    }
    return list.map((s, idx) => {
      const pgNum = (s.page || "").replace(/^p\./, "");
      const secPdf = d.has_pdf && pgNum ? `<a class="pg-link" href="${d.pdf_url}#page=${pgNum}" target="_blank" rel="noopener">PDF p.${esc(pgNum)} ↗</a>` : (s.page ? `<span class="mono" style="font-size:12px;color:var(--muted)">${esc(s.page)}</span>` : "");
      const matched = targetSec && (s.heading.includes(targetSec) || targetSec.includes(s.heading.slice(0, 6)));
      return `<div class="d-sec-box ${matched ? "focus" : ""}" id="dsec-${idx}" data-heading="${esc(s.heading)}">
        <div class="d-sec-head"><h4>${esc(plainText(s.heading))}</h4>${secPdf}</div>
        <div class="d-body">${formatRichText(s.body)}</div>
      </div>`;
    }).join("");
  };

  // 若点击了特定章节且不在默认精选里，自动切到全部章节视图
  const needAll = Boolean(targetSec && !d.sections.some(s => s.heading.includes(targetSec)) && d.all_sections && d.all_sections.length);
  let showAll = needAll || (!d.sections.length && d.all_sections && d.all_sections.length > 0);

  const drawContent = () => {
    const activeSecs = showAll ? (d.all_sections || []) : (d.sections || []);
    const tocHtml = showAll && activeSecs.length > 1
      ? `<div class="d-toc">${activeSecs.map((s, idx) => `<button type="button" class="chip sm" data-jump="dsec-${idx}">${esc(plainText(s.heading).slice(0, 22))}${s.page ? ` (${esc(s.page)})` : ""}</button>`).join("")}</div>`
      : "";

    $("#drawer-body").innerHTML = `
      <div class="d-kicker">${esc(c.id)} · ${esc(c.category)}</div>
      <h2 class="d-title">${esc(c.paper_title || c.problem_title)}</h2>
      <p class="d-meta">赛题：${esc(c.problem_title)}（${esc(grp)}） ｜ 获奖字段：${esc(c.award || "PDF 未标注等级")}</p>
      <div class="chips">
        ${(c.families || []).map(f => `<span class="tag">${esc(f)}</span>`).join("")}
        ${(c.techniques || []).map(t => `<span class="tag tech">${esc(t)}</span>`).join("")}
      </div>
      <div class="d-actions">
        ${d.has_pdf ? `<a class="btn sm" href="${pdfHref}" target="_blank" rel="noopener">打开 PDF 原文${targetPage ? ` (第 ${esc(targetPage)} 页)` : ""} ↗</a>` : ""}
        <button class="btn sm ghost" type="button" id="d-toggle-all">
          ${showAll ? `切换回重点建模章节 (${d.sections.length})` : `展开全部正文章节 (${(d.all_sections || []).length})`}
        </button>
        <button class="btn sm ghost" type="button" id="d-jump-cmp">同题多解横向对比 (${esc(grp)})</button>
      </div>
      ${note ? `<div class="d-coach"><strong>💡 专家拆解与同题定位：</strong>${esc(note)}</div>` : ""}
      <div class="d-block"><h3>子问题建模拆分</h3><table class="tbl">
        <thead><tr><th style="width:38px">#</th><th>子问题</th><th>模型</th><th>求解算法</th></tr></thead><tbody>
        ${sp.map(s => `<tr><td class="mono">${esc(s.no)}</td><td>${esc(s.question)}</td>
          <td>${esc((s.models || []).join("、")) || "—"}</td><td>${esc((s.algorithms || []).join("、")) || "—"}</td></tr>`).join("")}
      </tbody></table></div>
      <div class="d-block"><h3>摘要原文</h3><div class="d-abstract">${formatRichText(c.abstract || "（无）")}</div></div>
      <div class="d-block" id="d-sec-container">
        <h3>${showAll ? "论文全部正文章节" : "核心建模章节摘录"}</h3>
        ${tocHtml}
        ${renderSecList(activeSecs, showAll)}
      </div>`;

    const toggleBtn = $("#d-toggle-all");
    if (toggleBtn) {
      toggleBtn.onclick = () => { showAll = !showAll; drawContent(); };
    }
    const cmpBtn = $("#d-jump-cmp");
    if (cmpBtn) {
      cmpBtn.onclick = () => {
        closeDrawer();
        switchView("compare");
        loadCompare(grp);
      };
    }
    $$("[data-jump]", $("#drawer-body")).forEach(b => {
      b.onclick = () => {
        const el = document.getElementById(b.dataset.jump);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      };
    });

    if (targetSec) {
      const focusEl = $(".d-sec-box.focus", $("#drawer-body"));
      if (focusEl) setTimeout(() => focusEl.scrollIntoView({ behavior: "smooth", block: "center" }), 80);
    }
  };

  drawContent();
}

document.addEventListener("click", e => {
  const t = e.target.closest("[data-paper]");
  if (!t) return;
  e.preventDefault();
  showPaperDrawer(t.dataset.paper, t.dataset.sec || "", t.dataset.page || "");
});

/* ---------- 1. 概览 ---------- */
let OVERVIEW = null;
async function loadOverview() {
  OVERVIEW = await api("/api/overview");
  const o = OVERVIEW;
  $("#gnav-tag").textContent = `${o.papers} 篇 · ${o.multi_groups ?? o.problem_groups} 组同题 · ${o.chunks.toLocaleString()} 块`;

  const ev = o.eval || {}, rt = o.retrieval || {}, rh = o.retrieval_hard || {};
  const jg = o.eval_judgeable || { frozen: [0, 0], system: [0, 0] };
  const rv = x => x ? pct(...x) : 0;
  const rn = x => x ? `${x[0]}/${x[1]}` : "未找到";
  const rp = x => x ? `${pct(...x)}%` : "未找到";
  $("#stats").innerHTML = [
    [o.papers, "篇获奖范文", `${o.multi_groups ?? o.problem_groups} 组同题多解`],
    [o.chunks.toLocaleString(), "个知识块", `平均 ${o.avg_chunk_chars} 字`],
    [`${Math.round(o.page_coverage * 100)}%`, "块级页码覆盖", "可直跳 PDF 页码"],
    [`${jg.system[0]}/${jg.system[1]}`, "系统质量集可判", `冻结对照集 ${jg.frozen[0]}/${jg.frozen[1]}`],
  ].map(([num, lab, note]) => `
    <div class="stat"><div class="num">${num}</div><div class="lab">${lab} · ${note}</div></div>`).join("");

  bars($("#cat-bars"), Object.entries(o.categories).map(([k, v]) => ({ label: k, value: v, note: `${v} 篇` })),
    cat => { switchView("topics"); selectTopicChip(cat); });
  bars($("#fam-bars"), Object.entries(o.families).slice(0, 10).map(([k, v]) => ({ label: k, value: v, note: `${v} 篇` })),
    fam => filterPapersByMethod(fam));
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
    { label: "卡片四项核验率", value: 100, note: "30/30 (100%)" },
    { label: "年份跨度", value: 6, note: Object.keys(o.years).join(" / ") },
    { label: "受控词表维度", value: 19, note: "7 类 · 19 族 · 9 法" },
    { label: "检索基准题量", value: (rt.queries ?? 0) + (rh.queries ?? 0),
      note: rt.queries != null && rh.queries != null ? `${rt.queries}+${rh.queries} 题` : "未找到" },
  ]);
}

/* ---------- 2. 新题破题向导 ---------- */
let BP_META = null;
let LAST_BP = null;

/* ---------- 最近破题（localStorage，最多 5 条） ---------- */
const BP_HISTORY_KEY = "cumcm_kb_bp_history_v1";
const BP_HISTORY_MAX = 5;

function loadBPHistory() {
  try {
    const arr = JSON.parse(localStorage.getItem(BP_HISTORY_KEY) || "[]");
    return Array.isArray(arr)
      ? arr.filter(x => x && typeof x.t === "string" && x.t.trim()).slice(0, BP_HISTORY_MAX)
      : [];
  } catch (_) { return []; }
}

function saveBPHistory(list) {
  try { localStorage.setItem(BP_HISTORY_KEY, JSON.stringify(list.slice(0, BP_HISTORY_MAX))); } catch (_) {}
}

function bpHistoryTitle(text) {
  const one = String(text).replace(/\s+/g, " ").trim();
  return one.length > 40 ? one.slice(0, 40) + "…" : one;
}

function bpHistoryTime(ts) {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  const p = n => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function rememberBlueprint() {
  const text = $("#bp-text").value.trim().slice(0, SHARE_TEXT_LIMIT);
  if (!text) return;
  const entry = {
    t: text,
    c: $("#bp-cat").value || "",
    r: $$("#bp-traits .chip.on").map(b => b.dataset.trait),
    at: Date.now(),
  };
  const list = loadBPHistory().filter(x => x.t !== text);
  list.unshift(entry);
  saveBPHistory(list);
  renderBPHistory();
}

function applyHistoryEntry(h) {
  if (!h) return;
  $("#bp-text").value = String(h.t).slice(0, SHARE_TEXT_LIMIT);
  const cat = typeof h.c === "string" ? h.c : "";
  if (cat && [...$("#bp-cat").options].some(o => o.value === cat)) $("#bp-cat").value = cat;
  const traits = new Set(Array.isArray(h.r) ? h.r : []);
  $$("#bp-traits .chip").forEach(b => b.classList.toggle("on", traits.has(b.dataset.trait)));
  $$("#bp-presets .chip").forEach(b => b.classList.remove("on"));
  runBlueprint();
}

function renderBPHistory() {
  const box = $("#bp-history");
  if (!box) return;
  const list = loadBPHistory();
  box.style.display = list.length ? "" : "none";
  if (!list.length) { box.innerHTML = ""; return; }
  box.innerHTML = `
    <div class="bp-history-head">
      <span class="bp-label">最近破题（点击可恢复输入并重新生成）</span>
      <button type="button" class="bp-history-clear" id="bp-history-clear">清空历史</button>
    </div>
    <div class="chips" id="bp-history-list">
      ${list.map((h, i) => `<button type="button" class="chip sm bp-history-item" data-hist="${i}" title="${esc(String(h.t).slice(0, 120))}">
        <span class="bp-history-title">${esc(bpHistoryTitle(h.t))}</span>
        <span class="bp-history-time">${esc(bpHistoryTime(h.at))}</span>
      </button>`).join("")}
    </div>`;
  $("#bp-history-list").onclick = e => {
    const b = e.target.closest("[data-hist]");
    if (b) applyHistoryEntry(loadBPHistory()[Number(b.dataset.hist)]);
  };
  $("#bp-history-clear").onclick = () => {
    try { localStorage.removeItem(BP_HISTORY_KEY); } catch (_) {}
    renderBPHistory();
    toast("已清空最近破题记录");
  };
}

async function initBlueprint() {
  BP_META = await api("/api/blueprint/presets");
  $("#bp-cat").innerHTML = `<option value="">自动识别主力题型</option>` +
    BP_META.categories.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("");

  $("#bp-presets").innerHTML = BP_META.presets.map((p, i) =>
    `<button type="button" class="chip ${i === 0 ? "on" : ""}" data-preset="${esc(p.id)}" title="${esc(p.title)}">${esc(p.label)}</button>`
  ).join("");

  $("#bp-traits").innerHTML = BP_META.traits.map(t =>
    `<button type="button" class="chip sm" data-trait="${esc(t)}">${esc(t)}</button>`
  ).join("");

  if (!$("#bp-history")) {
    const box = document.createElement("div");
    box.id = "bp-history";
    box.className = "bp-history";
    $("#bp-text").insertAdjacentElement("afterend", box);
  }
  renderBPHistory();

  const applyPreset = preset => {
    $("#bp-text").value = preset.text;
    const set = new Set(preset.traits || []);
    $$("#bp-traits .chip").forEach(b => b.classList.toggle("on", set.has(b.dataset.trait)));
  };

  if (BP_META.presets.length) applyPreset(BP_META.presets[0]);

  $("#bp-presets").onclick = e => {
    const b = e.target.closest("[data-preset]");
    if (!b) return;
    $$("#bp-presets .chip").forEach(x => x.classList.toggle("on", x === b));
    const p = BP_META.presets.find(x => x.id === b.dataset.preset);
    if (p) { applyPreset(p); runBlueprint(); }
  };

  $("#bp-traits").onclick = e => {
    const b = e.target.closest("[data-trait]");
    if (b) b.classList.toggle("on");
  };

  $("#bp-clear").onclick = () => {
    $("#bp-text").value = "";
    $$("#bp-presets .chip").forEach(x => x.classList.remove("on"));
    $$("#bp-traits .chip").forEach(x => x.classList.remove("on"));
    $("#bp-out").innerHTML = "";
    $("#bp-meta").textContent = "";
    $("#bp-text").focus();
  };

  $("#bp-run").onclick = runBlueprint;
}

async function restoreBlueprintFromShare(data, keepHash) {
  switchView("blueprint");
  $("#bp-text").value = String(data.t).slice(0, SHARE_TEXT_LIMIT);
  const cat = typeof data.c === "string" ? data.c : "";
  if (cat && [...$("#bp-cat").options].some(o => o.value === cat)) $("#bp-cat").value = cat;
  const traits = new Set(Array.isArray(data.r) ? data.r : []);
  $$("#bp-traits .chip").forEach(b => b.classList.toggle("on", traits.has(b.dataset.trait)));
  $$("#bp-presets .chip").forEach(b => b.classList.remove("on"));
  if (keepHash) history.replaceState(null, "", keepHash);
  toast("已从分享链接载入赛题，正在自动生成破题方案…");
  await runBlueprint();
}

async function runBlueprint() {
  const text = $("#bp-text").value.trim();
  if (!text) { toast("请先输入赛题描述或点选上方场景"); return; }
  const useLlm = $("#bp-use-llm").checked;
  if (useLlm && !hasAnyLLM()) {
    toast("开启 AI 深度定制需先配置模型 Key（或取消勾选使用离线结构化破题）");
    $("#open-llm-modal").click();
    return;
  }
  const traits = $$("#bp-traits .chip.on").map(b => b.dataset.trait);
  const category = $("#bp-cat").value;

  $("#bp-meta").innerHTML = `<span class="spinner"></span> 正在拆解子问题并检索历年获奖范文${useLlm ? "（含大模型定制生成）" : ""}…`;
  $("#bp-out").innerHTML = "";

  try {
    const plan = await api("/api/blueprint", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        category,
        traits,
        use_llm: useLlm,
        llm_config: activeLLMOverride(),
      }),
    });
    LAST_BP = plan;
    $("#bp-meta").textContent = `已完成 · 耗时 ${plan.total_ms} ms`;
    renderBlueprintResult(plan);
    rememberBlueprint();
  } catch (err) {
    $("#bp-meta").textContent = "";
    $("#bp-out").innerHTML = `<div class="empty">破题生成失败：${esc(err.message)}</div>`;
  }
}

function renderBlueprintResult(plan) {
  const p = plan.parsed;
  const m = plan.matched;
  const g = plan.guards;
  const safeSlug = p.title.replace(/[^\u4e00-\u9fa5a-zA-Z0-9_-]+/g, "").slice(0, 18) || "新赛题";

  const groupsHtml = m.problem_groups.map(grp => `
    <div class="bp-gcard">
      <div>
        <div class="bp-ghead">
          <span class="bp-gid">${esc(grp.group_id)} · ${esc(grp.category)} · ${grp.paper_count} 篇获奖范文</span>
          ${grp.paper_count >= 2 ? `<button type="button" class="cite-inline" data-cmp="${esc(grp.group_id)}">横向对比该题 →</button>` : ""}
        </div>
        <div class="bp-gtitle">${esc(grp.problem_title)}</div>
        <div class="bp-gwhy">${esc(grp.why)}</div>
      </div>
      <div class="bp-gpapers">
        ${grp.papers.map(rp => `
          <div class="bp-gp-row">
            <button type="button" class="cite-inline" data-paper="${esc(rp.id)}">${esc(rp.id)}</button>
            <strong>${esc(rp.core)}</strong>
            ${rp.note ? `<span class="bp-gp-note">💡 ${esc(rp.note)}</span>` : ""}
          </div>`).join("")}
      </div>
    </div>`).join("");

  const subPlansHtml = plan.subproblem_plans.map(sp => {
    const br = sp.baseline_route;
    const ar = sp.advanced_route;
    return `
      <div class="sp-card">
        <div class="sp-head">
          <h3 class="sp-title">问题 ${sp.no}：${esc(sp.question)}</h3>
          <div class="chips">
            ${sp.recommended_families.map(f => `<span class="tag">${esc(f.name)} ×${f.papers.length}</span>`).join("")}
          </div>
        </div>
        <div class="route-dual">
          <div class="route-box base">
            <h4>✓ 稳健保底路线（主流高通过率组合）</h4>
            <div>${esc(br.summary)}</div>
            <div style="margin-top:8px">对标范文：${br.papers.map(pid => `<button type="button" class="cite-inline" data-paper="${esc(pid)}">${esc(pid)}</button>`).join(" ")}</div>
          </div>
          <div class="route-box adv">
            <h4>★ 冲奖进阶路线（同题差异化拔高）</h4>
            <div>${esc(ar.summary)}</div>
            <div style="margin-top:8px">进阶参考：${ar.papers.map(pid => `<button type="button" class="cite-inline" data-paper="${esc(pid)}">${esc(pid)}</button>`).join(" ")}</div>
            ${ar.coach_insight ? `<div class="route-tip">💡 <strong>范文亮点借鉴：</strong>${esc(ar.coach_insight)}</div>` : ""}
          </div>
        </div>
        <table class="tbl" style="margin-top:8px">
          <thead><tr><th style="width:130px">对标历史子问题</th><th>原问题表述</th><th>原文采用模型</th><th>求解算法</th></tr></thead>
          <tbody>
            ${sp.precedents.map(pr => `
              <tr>
                <td class="mono"><button type="button" class="cite-inline" data-paper="${esc(pr.paper)}">${esc(pr.paper)} Q${pr.sub_no}</button></td>
                <td>${esc(pr.question)}</td>
                <td>${esc(pr.models.join("、") || "—")}</td>
                <td>${esc(pr.algorithms.join("、") || "—")}</td>
              </tr>`).join("")}
          </tbody>
        </table>
        ${sp.evidence.length ? `<div style="margin-top:10px;font-size:12.5px;color:var(--muted)">
          ${sp.evidence.map(ev => `<div style="margin-top:4px">📖 <button type="button" class="cite-inline" data-paper="${esc(ev.paper)}" data-sec="${esc(ev.section)}" data-page="${ev.page || ""}">[${esc(ev.paper)} §${esc(plainText(ev.section))}${ev.page ? ` p.${ev.page}` : ""}]</button> ${formatRichText(ev.text.slice(0, 145))}…</div>`).join("")}
        </div>` : ""}
      </div>`;
  }).join("");

  const llmHtml = plan.llm_custom && plan.llm_custom.answer ? `
    <h2 class="bp-sec-title">三、AI 针对本题的深度定制建模方案 <span class="tag">${esc(plan.llm_custom.model)}</span></h2>
    <div class="card white md">
      ${md(plan.llm_custom.answer)}
      ${(plan.llm_custom.unknown_papers || []).length
        ? `<p class="warn">注意：模型提到了材料外论文编号 ${esc(plan.llm_custom.unknown_papers.join("、"))}，请以知识库卡片为准。</p>` : ""}
    </div>` : "";

  const secOffset = llmHtml ? ["四", "五", "六"] : ["三", "四", "五"];

  $("#bp-out").innerHTML = `
    <div class="bp-result-bar">
      <div class="bp-badges">
        <span class="tag cat">${esc(p.primary_category)}</span>
        ${p.secondary_category ? `<span class="tag">交叉：${esc(p.secondary_category)}</span>` : ""}
        ${p.traits.map(t => `<span class="tag" style="background:#fff">${esc(t)}</span>`).join("")}
      </div>
      <div class="bp-actions">
        <button type="button" class="btn sm" id="bp-copy-md">复制完整破题提纲</button>
        <button type="button" class="btn sm ghost" id="bp-share-link">复制分享链接</button>
        <button type="button" class="btn sm ghost" id="bp-dl-md">下载 .md 提纲文件</button>
        <button type="button" class="btn sm ghost" id="bp-to-ask">去问答页追问细节 →</button>
      </div>
    </div>

    ${m.gap_warning ? `<div class="bp-gap-warn">${esc(m.gap_warning)}</div>` : ""}

    <h2 class="bp-sec-title">一、最相似历年国赛真题对标（点编号看原文与 PDF）</h2>
    <div class="bp-group-grid">${groupsHtml}</div>

    <h2 class="bp-sec-title">二、分问建模方案推荐（保底路线 vs 冲奖进阶）</h2>
    ${p.auto_decomposed ? `<p class="lede" style="font-size:13px;margin:0 0 12px">注：输入未显式标出小问编号，已按「${esc(p.primary_category)}」标准三问递进结构自动拆解。</p>` : ""}
    ${subPlansHtml}

    ${llmHtml}

    <h2 class="bp-sec-title">${secOffset[0]}、防失分红线与获奖论文检验套路</h2>
    <div class="grid cols-2">
      <div class="card">
        <h3>本类赛题高频失分预警</h3>
        <ul style="margin:0;padding-left:18px;font-size:13.5px;line-height:1.7">
          ${g.pitfalls.map(pf => `<li>${esc(pf)}</li>`).join("")}
        </ul>
      </div>
      <div class="card">
        <h3>获奖范文「灵敏度与稳健性检验」写法参考</h3>
        <div style="display:flex;flex-direction:column;gap:10px;font-size:13px">
          ${g.sensitivity_examples.map(se => `
            <div>
              <button type="button" class="cite-inline" data-paper="${esc(se.paper)}" data-sec="${esc(se.section)}" data-page="${se.page || ""}">[${esc(se.paper)} §${esc(plainText(se.section))}${se.page ? ` p.${se.page}` : ""}]</button>
              <div style="margin-top:4px;color:#3a3a3f;line-height:1.6">${formatRichText(se.snippet)}…</div>
            </div>`).join("")}
        </div>
      </div>
    </div>

    <h2 class="bp-sec-title">${secOffset[1]}、国赛高分摘要填空骨架
      <button type="button" class="btn sm ghost" id="bp-copy-abs">复制摘要骨架</button>
    </h2>
    <div class="card white" style="font-size:13.5px;line-height:1.75">
      ${g.abstract_template.map(ln => `<p style="margin:8px 0">${esc(ln)}</p>`).join("")}
    </div>

    <h2 class="bp-sec-title">${secOffset[2]}、三人队 72 小时推进时间表</h2>
    <div class="card white">
      <table class="tbl">
        <thead><tr><th style="width:165px">时间窗口</th><th>建模手</th><th>编程手</th><th>写作手</th></tr></thead>
        <tbody>
          ${g.team_schedule.map(r => `<tr><td class="mono"><strong>${esc(r.window)}</strong></td><td>${esc(r.modeling)}</td><td>${esc(r.coding)}</td><td>${esc(r.writing)}</td></tr>`).join("")}
        </tbody>
      </table>
    </div>`;

  $("#bp-copy-md").onclick = () => copyText(plan.markdown, "已复制完整 Markdown 破题提纲");
  $("#bp-share-link").onclick = () => {
    if (!$("#bp-text").value.trim()) { toast("请先输入赛题描述再分享"); return; }
    const hash = buildShareHash();
    history.replaceState(null, "", hash);
    copyText(`${location.href.split("#")[0]}${hash}`, "已复制分享链接（赛题、题型与特征已编码）");
  };
  $("#bp-dl-md").onclick = () => downloadFile(`${safeSlug}_破题提纲.md`, plan.markdown);
  $("#bp-copy-abs").onclick = () => copyText(g.abstract_template.join("\n\n"), "已复制国赛摘要写作骨架");
  $("#bp-to-ask").onclick = () => {
    const topGrp = m.problem_groups[0];
    if (topGrp) {
      $("#aq").value = `${topGrp.group_id.replace("-", " 年 ")} 题（${topGrp.problem_title}）的几篇获奖论文建模路线有什么差异？`;
      switchView("ask");
      runAsk();
    }
  };
  $$("[data-cmp]", $("#bp-out")).forEach(b => {
    b.onclick = () => { switchView("compare"); loadCompare(b.dataset.cmp); };
  });
}

/* ---------- 3. 同题多解横向对比矩阵 ---------- */
async function loadCompare(selectedGroup = "") {
  const url = selectedGroup ? `/api/compare?group=${encodeURIComponent(selectedGroup)}` : `/api/compare`;
  const d = await api(url);
  $("#cmp-chips").innerHTML = d.groups.map(g =>
    `<button type="button" class="chip ${g.group_id === d.selected ? "on" : ""}" data-grp="${esc(g.group_id)}">
      ${esc(g.group_id)} ${esc(g.problem_title)} <span style="opacity:.6">×${g.count}</span>
    </button>`).join("");

  $("#cmp-chips").onclick = e => {
    const b = e.target.closest("[data-grp]");
    if (b) loadCompare(b.dataset.grp);
  };

  const papers = d.papers || [];
  if (!papers.length) {
    $("#cmp-toolbar").innerHTML = "";
    $("#cmp-body").innerHTML = `<div class="empty">暂无可对比论文</div>`;
    return;
  }

  const maxSub = Math.max(...papers.map(p => (p.subproblems || []).length), 1);
  const title = papers[0].problem_title;
  const cat = papers[0].category;

  $("#cmp-toolbar").innerHTML = `
    <div>
      <strong>${esc(d.selected)}《${esc(title)}》</strong>
      <span class="tag cat" style="margin-left:8px">${esc(cat)}</span>
      <span style="font-size:13px;color:var(--muted);margin-left:8px">共 ${papers.length} 篇获奖范文并排对照</span>
    </div>
    <div style="display:flex;gap:8px">
      <button type="button" class="btn sm ghost" id="cmp-ask-btn">在问答页生成该题对比总结 →</button>
    </div>`;

  $("#cmp-ask-btn").onclick = () => {
    const [yr, lt] = d.selected.split("-");
    $("#aq").value = `${yr} 年 ${lt} 题（${title}）各篇获奖论文的建模路线有什么异同？`;
    switchView("ask");
    runAsk();
  };

  let subRows = "";
  for (let no = 1; no <= maxSub; no++) {
    subRows += `<tr>
      <th>问题 ${no}</th>
      ${papers.map(p => {
        const sp = (p.subproblems || []).find(s => Number(s.no) === no);
        if (!sp) return `<td style="color:var(--muted)">—</td>`;
        return `<td>
          <div style="font-weight:600;margin-bottom:4px">${esc(sp.question)}</div>
          <div><span style="color:var(--muted)">模型：</span>${esc((sp.models || []).join("、") || "—")}</div>
          <div><span style="color:var(--muted)">算法：</span>${esc((sp.algorithms || []).join("、") || "—")}</div>
        </td>`;
      }).join("")}
    </tr>`;
  }

  $("#cmp-body").innerHTML = `
    <div class="cmp-wrap">
      <table class="cmp-table">
        <thead>
          <tr>
            <th>对比维度</th>
            ${papers.map(p => `
              <th>
                <button type="button" class="cite-inline" data-paper="${esc(p.id)}" style="font-size:13px">${esc(p.id)} ↗</button>
                <div style="margin-top:5px">${esc(p.paper_title || p.problem_title)}</div>
              </th>`).join("")}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>专家拆解亮点</th>
            ${papers.map(p => `<td>${p.coach_note ? `<div class="cmp-note">💡 ${esc(p.coach_note)}</div>` : "—"}</td>`).join("")}
          </tr>
          <tr>
            <th>受控模型族</th>
            ${papers.map(p => `<td><div class="chips">${(p.families || []).map(f => `<span class="tag" style="background:var(--gray)">${esc(f)}</span>`).join("")}</div></td>`).join("")}
          </tr>
          <tr>
            <th>全文核心算法</th>
            ${papers.map(p => `<td>${esc((p.algorithms || []).join("、") || "—")}</td>`).join("")}
          </tr>
          ${subRows}
          <tr>
            <th>交叉检验方法</th>
            ${papers.map(p => `<td>${esc((p.techniques || []).join("、") || "—")}</td>`).join("")}
          </tr>
        </tbody>
      </table>
    </div>`;
}

/* ---------- 5. 题型聚合 ---------- */
function selectTopicChip(cat) {
  const btn = $(`#topic-chips .chip[data-cat="${CSS.escape(cat)}"]`);
  if (btn) btn.click();
}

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
      <span class="pid">${esc(p.id)}</span>
      <span class="rtitle">${esc(p.title)} <span style="color:var(--muted);font-size:12.5px">· ${esc(p.problem)}</span></span>
    </div>`).join("");
  const pack = arr => arr.slice(0, 10).map(x => ({ label: x.name, value: x.papers.length, note: `${x.papers.length} 篇` }));

  let table = "";
  for (const [no, rows] of Object.entries(d.by_problem)) {
    table += `<h3 class="sub-h">问题 ${no}</h3><table class="tbl">
      <thead><tr><th style="width:130px">论文</th><th style="width:240px">问题</th><th>模型</th><th>算法</th></tr></thead><tbody>
      ${rows.map(r => `<tr><td class="mono"><a href="javascript:void 0" data-paper="${esc(r.id)}">${esc(r.id)}</a></td>
        <td>${esc(r.question)}</td><td>${esc(r.models.join("、")) || "—"}</td><td>${esc(r.algorithms.join("、")) || "—"}</td></tr>`).join("")}
      </tbody></table>`;
  }

  $("#topic-body").innerHTML = `
    <div style="display:flex;justify-content:flex-end;margin-bottom:10px">
      <button type="button" class="btn sm ghost" id="topic-copy-md">复制该题型聚合 Markdown</button>
    </div>
    <div class="card"><h3>命中论文（点击查看卡片、全文与 PDF）</h3><div class="rows" id="topic-papers">${plist || `<div class="empty">该题型在当前 30 篇语料中为 0 篇：明确标注语料缺口，不混入泛化统计。</div>`}</div></div>
    <div class="grid cols-3" style="margin-top:18px">
      <div class="card"><h3>模型族（点击反查论文）</h3><div class="bars" id="t-fam"></div></div>
      <div class="card"><h3>具体模型（点击反查）</h3><div class="bars" id="t-mod"></div></div>
      <div class="card"><h3>求解算法（点击反查）</h3><div class="bars" id="t-alg"></div></div>
    </div>
    <div class="card" style="margin-top:18px"><h3>交叉方法（非模型族，点击反查）</h3><div class="bars" id="t-tech"></div></div>
    ${table ? `<div class="card" style="margin-top:18px">${table}</div>` : ""}`;

  $("#topic-copy-md").onclick = () => copyText(d.markdown || "", `已复制「${cat}」聚合报告`);
  bars($("#t-fam"), pack(d.families), m => filterPapersByMethod(m));
  bars($("#t-mod"), pack(d.models), m => filterPapersByMethod(m));
  bars($("#t-alg"), pack(d.algorithms), m => filterPapersByMethod(m));
  bars($("#t-tech"), pack(d.techniques || []), m => filterPapersByMethod(m));
}

/* ---------- 6. 论文浏览（支持方法反查过滤） ---------- */
let PAPERS = [];
let ACTIVE_METHOD_FILTER = "";

function filterPapersByMethod(methodName) {
  ACTIVE_METHOD_FILTER = methodName;
  $("#paper-year").value = "";
  $("#paper-cat").value = "";
  $("#paper-q").value = "";
  switchView("papers");
  renderPapers();
}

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
  const mf = ACTIVE_METHOD_FILTER.trim().toLowerCase();

  const pill = $("#paper-method-pill");
  if (ACTIVE_METHOD_FILTER) {
    pill.style.display = "inline-flex";
    pill.innerHTML = `方法过滤：${esc(ACTIVE_METHOD_FILTER)} <button type="button" title="清除">×</button>`;
    pill.querySelector("button").onclick = () => { ACTIVE_METHOD_FILTER = ""; renderPapers(); };
  } else {
    pill.style.display = "none";
  }

  const rows = PAPERS.filter(p => {
    if (y && String(p.year) !== y) return false;
    if (c && p.category !== c) return false;
    if (mf) {
      const bag = [...(p.families || []), ...(p.techniques || []), ...(p.algorithms || []), p.coach_note || ""].join(" ").toLowerCase();
      if (!bag.includes(mf)) return false;
    }
    if (q) {
      const hay = [p.id, p.paper_title, p.problem_title, ...(p.families || []), ...(p.algorithms || []), p.coach_note || ""].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  $("#paper-count").textContent = `${rows.length} 篇`;
  $("#paper-list").innerHTML = rows.map(p => `
    <div class="pcard" data-paper="${esc(p.id)}">
      <div class="pid">${esc(p.id)}</div>
      <div class="pt">${esc(p.paper_title || p.problem_title)}</div>
      <div class="pq">${esc(p.problem_title)} · ${p.n_sub} 问</div>
      ${p.coach_note ? `<div class="pnote">💡 ${esc(p.coach_note)}</div>` : ""}
      <div class="tags"><span class="tag cat">${esc(p.category)}</span>${(p.families || []).slice(0, 2).map(f => `<span class="tag">${esc(f)}</span>`).join("")}</div>
    </div>`).join("") || `<div class="empty">没有命中论文</div>`;
}

/* ---------- 7. 跨论文检索 ---------- */
const TERM_STYLE = "background:#fff0b3;border-radius:3px;padding:0 1px";
function highlight(text, q) {
  let h = formatRichText(text);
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
  $("#search-meta").innerHTML = `<span class="spinner"></span> 检索中${mode !== "bm25" && !IS_STATIC ? "（首次向量检索需加载 bge-m3 模型）" : ""}…`;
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
          <span class="pid" data-paper="${esc(r.paper)}" data-sec="${esc(r.section)}" data-page="${r.page || ""}">${esc(r.paper)}</span>
          <span class="sec">${esc(plainText(r.section))}</span>
          ${r.page && !IS_STATIC ? `<a class="pg-link" href="/api/pdf/${encodeURIComponent(r.paper)}#page=${r.page}" target="_blank" rel="noopener" title="在新标签页打开 PDF 第 ${r.page} 页">PDF p.${esc(r.page)} ↗</a>` : (r.page ? `<span class="pg-link" data-paper="${esc(r.paper)}" data-sec="${esc(r.section)}" data-page="${r.page}" style="cursor:pointer">原文 p.${esc(r.page)}</span>` : "")}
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

/* ---------- 4. 溯源问答 ---------- */
async function runAsk() {
  const q = $("#aq").value.trim();
  if (!q) return;
  const route = $("#aroute").value;
  $("#ask-meta").innerHTML = `<span class="spinner"></span> 正在路由检索并生成答案…`;
  $("#ask-out").innerHTML = "";
  try {
    const d = await api("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: q,
        route,
        offline_fallback: true,
        llm_config: activeLLMOverride(),
      }),
    });
    const llm = d.llm || {};
    $("#ask-meta").textContent = `${d.route.label} · ${llm.model} · ${Math.round(d.total_ms)} ms`
      + (d.note ? ` · ${d.note}` : "");

    const offlineNotice = d.offline_mode ? `
      <div class="offline-banner">
        <span>⚡ <strong>离线结构化证据速答模式</strong>：未配置生成模型 API Key，以下结论直接由知识库卡片与检索原文拼装（零幻觉）。</span>
        <button type="button" class="btn sm ghost" id="banner-cfg-btn">配置大模型生成深度归纳</button>
      </div>` : "";

    const cites = (d.citations || []).map(c =>
      `<button class="cite" data-paper="${esc(c.paper)}" data-sec="${esc(c.section || "")}" data-page="${c.page || ""}">${esc(c.paper)}`
      + `${c.section ? " §" + esc(plainText(c.section)) : ""}${c.page ? " p." + c.page : ""}</button>`).join("");
    const bad = (d.unknown_papers || []).length
      ? `<p class="warn">答案引用了材料外的论文：${esc(d.unknown_papers.join("、"))}</p>` : "";
    const ev = (d.evidence || []).map(e => {
      const pm = e.ref.match(/\[(20\d{2}-[A-E]-\d{3,4})/);
      const pid = pm ? pm[1] : "";
      return `<div class="ev-row">
        <span class="ev-ref" ${pid ? `data-paper="${esc(pid)}"` : ""}>${esc(plainText(e.ref))}</span>
        <p>${formatRichText(e.text.slice(0, 600))}${e.text.length > 600 ? "…" : ""}</p>
      </div>`;
    }).join("");

    $("#ask-out").innerHTML = offlineNotice + md(d.answer) + bad
      + `<div class="cites">
          ${cites}
          <button type="button" class="btn sm ghost" id="ask-copy-btn" style="margin-left:auto">复制回答 Markdown</button>
        </div>`
      + (ev ? `<details class="ev"><summary>核验底层喂入的 ${d.evidence.length} 条原始材料</summary>${ev}</details>` : "");

    const bBtn = $("#banner-cfg-btn");
    if (bBtn) bBtn.onclick = () => $("#open-llm-modal").click();
    const cpBtn = $("#ask-copy-btn");
    if (cpBtn) cpBtn.onclick = () => copyText(`## 问题：${d.question}\n\n${d.answer}`, "已复制回答 Markdown");
  } catch (e) {
    $("#ask-meta").textContent = "";
    $("#ask-out").innerHTML = `<div class="empty">回答失败：${esc(e.message)}</div>`;
  }
}
$("#aask").onclick = runAsk;
$("#aq").addEventListener("keydown", e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) runAsk(); });
$$(".ask-ex button").forEach(b => {
  b.onclick = () => { $("#aq").value = b.dataset.q; runAsk(); };
});

/* ---------- 8. 评测报告 ---------- */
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

/* ---------- 启动引导 ---------- */
function applyStaticMode() {
  if (!IS_STATIC) return;
  document.body.classList.add("is-static");
  const sel = $("#smode");
  if (sel) {
    sel.innerHTML = `<option value="bm25" selected>BM25 关键词（线上版）</option>`;
  }
  const lede = $("#view-search .lede");
  if (lede) lede.textContent = "问“哪几篇用了 X”保留按论文去重；线上版在浏览器内实时计算 BM25（本地完整版另含 bge-m3 语义检索与重排）。点页码可直接定位原文章节。";
  const askCfgHint = $("#llm-env-hint");
  if (askCfgHint) askCfgHint.textContent = "线上版由浏览器直接调用你填写的接口，密钥不经过任何第三方服务器。";
}

(async function boot() {
  applyStaticMode();
  await initLLMConfig();
  await loadOverview();
  await Promise.all([
    initBlueprint(),
    loadCompare(),
    loadTopics(),
    loadPapers(),
    loadAnswers(),
  ]);
  const rawHash = location.hash;
  const view = rawHash.replace(/^#/, "").split("?")[0];
  if (view && $(`#view-${view}`)) switchView(view);
  const share = readSharePayload(rawHash);
  if (share) restoreBlueprintFromShare(share, rawHash);
  if (IS_STATIC) setTimeout(() => window.KBEngine.warmup().catch(() => {}), 300);
})();
