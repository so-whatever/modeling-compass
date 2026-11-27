/* 建模罗盘 · 浏览器端引擎（Qoder Sites 静态版）
 *
 * 与 Python 后端（src/search.py / src/qa.py / src/blueprint.py）逐函数对齐：
 *   - BM25：汉字 bigram + 单字 + 英文词，k1=1.5, b=0.75
 *   - 四路问答路由 + 证据拼装 + 离线结构化速答 + 引用校验
 *   - 新题破题向导：子问题拆解 → 真题组匹配 → 双路线推荐 → 检验套路 → Markdown 提纲
 * 线上版不加载 2.2 GB 的 bge-m3，语义检索/重排模式自动回落 BM25（tests/test_engine.js 保证与 Python 结果一致）。
 */
(function (root) {
  "use strict";

  const DATA_BASE = root.KB_DATA_BASE || "data/";
  let CORE = null;
  let CHUNKS = null;
  let CHUNK_BM25 = null;
  let CARD_BM25 = null;
  let SP_INDEX = null;
  const PAPER_CACHE = {};

  /* ---------- 数据加载 ---------- */
  async function loadJSON(path) {
    const r = await root.fetch(DATA_BASE + path);
    if (!r.ok) throw new Error(`加载 ${path} 失败（HTTP ${r.status}）`);
    return r.json();
  }
  async function ensureCore() {
    if (!CORE) CORE = await loadJSON("core.json");
    return CORE;
  }
  async function ensureChunks() {
    if (!CHUNKS) {
      const raw = await loadJSON("chunks.json");
      CHUNKS = raw.map(r => ({ paper: r[0], title: r[1], page: r[2], text: r[3] }));
    }
    return CHUNKS;
  }
  function chunkBM25() {
    if (!CHUNK_BM25) CHUNK_BM25 = new BM25(CHUNKS.map(c => c.text));
    return CHUNK_BM25;
  }
  async function paperDetail(id) {
    if (!/^20\d{2}-[A-E]-\d{3,4}$/.test(id)) throw new Error(`${id} 不存在`);
    if (!PAPER_CACHE[id]) PAPER_CACHE[id] = await loadJSON(`papers/${id}.json`);
    return PAPER_CACHE[id];
  }

  /* ---------- 通用工具（对齐 Python 语义） ---------- */
  const cmpStr = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const round = (x, n) => { const p = Math.pow(10, n); return Math.round(x * p) / p; };
  const strip = s => String(s ?? "").trim();
  function nowISO() {
    const d = new Date();
    const pad = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  /** Counter.most_common：按计数降序，并列保持首次出现顺序 */
  function mostCommon(map, n) {
    const arr = [...map.entries()].sort((a, b) => b[1] - a[1]);
    return n == null ? arr : arr.slice(0, n);
  }
  function inc(map, key, by = 1) { map.set(key, (map.get(key) || 0) + by); }

  /* ---------- 检索：BM25 / top / distinct_papers ---------- */
  function tokenize(text) {
    const t = String(text).toLowerCase();
    const toks = t.match(/[a-z0-9_.\-]+/g) || [];
    const cjk = t.match(/[\u4e00-\u9fff]+/g) || [];
    for (const seg of cjk) {
      for (let i = 0; i < seg.length - 1; i++) toks.push(seg.slice(i, i + 2));
      for (const ch of seg) toks.push(ch);
    }
    return toks;
  }

  class BM25 {
    constructor(docs, k1 = 1.5, b = 0.75) {
      this.k1 = k1; this.b = b;
      this.tfs = docs.map(d => {
        const m = new Map();
        for (const tk of tokenize(d)) m.set(tk, (m.get(tk) || 0) + 1);
        return m;
      });
      this.lens = this.tfs.map(m => { let s = 0; for (const v of m.values()) s += v; return s; });
      this.avg = this.lens.reduce((a, x) => a + x, 0) / Math.max(this.lens.length, 1);
      this.df = new Map();
      for (const m of this.tfs) for (const k of m.keys()) this.df.set(k, (this.df.get(k) || 0) + 1);
      this.n = docs.length;
    }
    scores(query) {
      const q = [...new Set(tokenize(query))];
      const w = [];
      for (const tk of q) {
        const df = this.df.get(tk);
        if (!df) continue;
        w.push([tk, Math.log(1 + (this.n - df + 0.5) / (df + 0.5))]);
      }
      const { k1, b, avg } = this;
      return this.tfs.map((tf, i) => {
        let s = 0;
        const dl = this.lens[i];
        for (const [tk, idf] of w) {
          const f = tf.get(tk);
          if (!f) continue;
          s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / avg));
        }
        return s;
      });
    }
  }

  function top(scores, n) {
    const idx = scores.map((_, i) => i);
    idx.sort((a, b) => scores[b] - scores[a]);
    return idx.slice(0, n);
  }
  function distinctPapers(idxs, chunks, n) {
    const out = [], seen = new Set();
    for (const i of idxs) {
      const p = chunks[i].paper;
      if (seen.has(p)) continue;
      seen.add(p);
      out.push(i);
      if (out.length >= n) break;
    }
    return out;
  }
  function retrieve(q, k = 6, perPaper = false) {
    const pool = perPaper ? 200 : 50;
    const rank = top(chunkBM25().scores(q), pool);
    const idxs = perPaper ? distinctPapers(rank, CHUNKS, k) : rank.slice(0, k);
    return idxs.map(i => CHUNKS[i]);
  }

  /* ---------- 问答：路由 ---------- */
  function detectCategory(q) {
    const ql = q.toLowerCase();
    let best = null, score = 0;
    for (const [cat, kws] of Object.entries(CORE.taxonomy.category_keywords)) {
      const s = kws.filter(k => ql.includes(k)).length;
      if (s > score) { best = cat; score = s; }
    }
    return best;
  }

  function routeQuestion(q) {
    let m = q.match(/(20\d{2})-([A-E])-(\d{3,4})/);
    if (m) {
      return { kind: "locate", year: m[1], letter: m[2], paper_no: m[3],
               label: `定位 ${m[1]}-${m[2]}-${m[3]}`, why: "问题里给了论文编号" };
    }
    m = q.match(/(20\d{2})\s*年\s*([A-E])\s*题/);
    if (m) {
      const year = m[1], letter = m[2];
      const no = q.slice(m.index).match(/([A-E])\s*题[^\d，。？?]{0,4}?(\d{1,4})\s*号/);
      if (no) {
        return { kind: "locate", year, letter, paper_no: no[2],
                 label: `定位 ${year}-${letter}-${no[2]}`, why: "问题指向某年某题的某篇论文" };
      }
      return { kind: "locate", year, letter, label: `定位 ${year}-${letter}`, why: "问题指向某年某题" };
    }
    const cat = detectCategory(q);
    if (cat && CORE.qa.broad.some(k => q.includes(k))) {
      return { kind: "aggregate", category: cat, label: `聚合 ${cat}`, why: "问了「这类题」的通用做法，命中题型关键词" };
    }
    if (CORE.qa.compare.some(k => q.includes(k))) {
      return { kind: "compare", label: "同题对比", why: "问的是同一题多篇论文的差异" };
    }
    const perPaper = ["哪几篇", "哪些论文", "哪篇", "几篇论文", "哪些文献", "哪些获奖", "哪些题"].some(k => q.includes(k));
    return { kind: "detail", label: "细节检索", per_paper: perPaper,
             why: perPaper ? "问「哪几篇」→ 按论文去重" : "默认走跨论文细节检索" };
  }

  function forcedRoute(q, kind) {
    const r = routeQuestion(q);
    if (r.kind === kind) return r;
    if (kind === "detail") return { kind: "detail", label: "细节检索", why: "命令行指定" };
    if (kind === "compare") return { kind: "compare", label: "同题对比", why: "命令行指定" };
    if (kind === "aggregate") {
      const cat = r.category || detectCategory(q);
      if (!cat) throw new Error("--route aggregate 无法判断题型，请改用可识别题型的问题");
      return { kind: "aggregate", category: cat, label: `聚合 ${cat}`, why: "命令行指定" };
    }
    if (kind === "locate") throw new Error("--route locate 需要问题里带「某年某题」或论文编号");
    return r;
  }

  /* ---------- 问答：证据拼装 ---------- */
  function cite(paper, section, page) {
    const sec = section ? ` §${section}` : "";
    const pg = page ? ` p.${page}` : "";
    return `[${paper}${sec}${pg}]`;
  }
  const used = mats => mats.reduce((a, m) => a + m.text.length, 0);
  function addMat(mats, text, paper, section, page, kind, limit = null) {
    let room = CORE.qa.max_context_chars - used(mats);
    if (limit != null) room = Math.min(room, limit);
    if (room <= 200) return 0;
    const t = strip(text).slice(0, room);
    if (!t) return 0;
    const n = mats.length + 1;
    mats.push({ n, paper, section, page, kind, text: t });
    return n;
  }
  function cardBrief(c, abstractChars = 500) {
    const lines = [
      `题名：${c.paper_title || c.problem_title || ""}`,
      `赛题：${c.problem_title || ""} ｜ 题型：${c.category || ""} ｜ 获奖等级：${c.award || "未标注"}`,
      `模型族：${(c.families || []).join("、") || "无"}`,
    ];
    if ((c.techniques || []).length) lines.push(`交叉方法：${c.techniques.join("、")}`);
    for (const sp of c.subproblems || []) {
      lines.push(`问题 ${sp.no}：${sp.question || ""} ｜ 模型=${(sp.models || []).join("、") || "无"} ｜ 算法=${(sp.algorithms || []).join("、") || "无"}`);
    }
    if ((c.algorithms || []).length) lines.push(`全文算法：${c.algorithms.join("、")}`);
    const ab = strip(c.abstract);
    if (ab && abstractChars > 0) lines.push("摘要：" + ab.slice(0, abstractChars).replace(/\n/g, " "));
    return lines.join("\n");
  }

  async function buildContext(question, route, cards) {
    const mats = [];
    const k = route.kind;
    const Q = CORE.qa;

    if (k === "locate") {
      let group = cards.filter(c => String(c.year) === route.year && c.letter === route.letter);
      if (!group.length) return { materials: [], note: `语料里没有 ${route.year}-${route.letter} 的论文` };
      if (route.paper_no) {
        const one = group.filter(c => parseInt(c.id.split("-").pop(), 10) === parseInt(route.paper_no, 10));
        if (!one.length) {
          return { materials: [], note: `语料里没有 ${route.year}-${route.letter}-${route.paper_no}；同题在库论文：` + group.map(c => c.id).join("、") };
        }
        group = one;
      }
      const n = group.length;
      const cardCap = Math.floor(Math.floor(Q.max_context_chars * Q.card_share) / n);
      const abstract = n === 1 ? 1600 : (n <= 2 ? 500 : 300);
      for (const c of group) addMat(mats, cardBrief(c, abstract), c.id, "卡片字段", null, "card", cardCap);
      const per = n <= 2 ? 3 : 1;
      const details = await Promise.all(group.map(c => paperDetail(c.id)));
      const papers = group.map((c, i) => [c, details[i]]).filter(([, d]) => d && d.source);
      const share = Math.floor((Q.max_context_chars - used(mats)) / Math.max(papers.length, 1));
      for (const [c, d] of papers) {
        let left = share;
        for (const sec of (d.qa_sections || []).slice(0, per)) {
          if (left <= 200) break;
          const body = sec.body.slice(0, Math.min(Q.section_max_chars, left));
          if (addMat(mats, body, c.id, sec.heading, sec.page, "section")) left -= mats[mats.length - 1].text.length;
        }
      }
      return { materials: mats, note: `同一题共 ${n} 篇：` + group.map(c => c.id).join("、") };
    }

    if (k === "aggregate") {
      const sub = cards.filter(c => (c.category || "").includes(route.category));
      if (!sub.length) return { materials: [], note: `语料里没有「${route.category}」的卡片` };
      const fam = new Map(), mod = new Map(), alg = new Map();
      for (const c of sub) {
        for (const f of new Set(c.families || [])) inc(fam, f);
        for (const sp of c.subproblems || []) {
          for (const m of new Set(sp.models || [])) inc(mod, m);
          for (const a of new Set(sp.algorithms || [])) inc(alg, a);
        }
      }
      const lines = [
        `题型「${route.category}」共 ${sub.length} 篇：` + sub.map(c => `${c.id}《${c.paper_title || c.problem_title || ""}》`).join("、"),
        "模型族计数：" + mostCommon(fam).map(([a, b]) => `${a}×${b}`).join("；"),
        "模型名计数：" + mostCommon(mod, 18).map(([a, b]) => `${a}×${b}`).join("；"),
        "算法计数：" + mostCommon(alg, 18).map(([a, b]) => `${a}×${b}`).join("；"),
      ];
      addMat(mats, lines.join("\n"), "语料统计", "卡片聚合", null, "stats");
      const cardRoom = Q.max_context_chars - used(mats) - Q.agg_chunk_reserve;
      const cardCap = Math.max(Math.floor(cardRoom / sub.length), 300);
      for (const c of sub) addMat(mats, cardBrief(c, 0), c.id, "卡片字段", null, "card", cardCap);
      for (const ch of retrieve(question, 4)) addMat(mats, ch.text, ch.paper, ch.title, ch.page || null, "chunk");
      return { materials: mats, note: `${route.category} 共 ${sub.length} 篇卡片` };
    }

    if (k === "compare") {
      const ranks = top(chunkBM25().scores(question), 60);
      const vote = new Map();
      for (const i of ranks.slice(0, 60)) {
        const [y, l] = CHUNKS[i].paper.split("-");
        inc(vote, `${y}|${l}`);
      }
      const groups = new Map();
      for (const c of cards) inc(groups, `${c.year}|${c.letter}`);
      const cands = [...vote.entries()].filter(([yl, cnt]) => cnt >= 2 && (groups.get(yl) || 0) >= 2);
      if (!cands.length) return buildContext(question, { kind: "detail", label: "细节检索" }, cards);
      cands.sort((a, b) => (b[1] - a[1]) || cmpStr(b[0], a[0]));
      const [year, letter] = cands[0][0].split("|");
      return buildContext(question, { kind: "locate", year, letter, label: `同题对比 ${year}-${letter}` }, cards);
    }

    for (const ch of retrieve(question, 6, Boolean(route.per_paper))) {
      addMat(mats, ch.text, ch.paper, ch.title, ch.page || null, "chunk");
    }
    return { materials: mats, note: "跨论文细节检索 top-6" + (route.per_paper ? "（按论文去重）" : "") };
  }

  function renderMaterials(mats) {
    return mats.map(m => `【材料 ${m.n}】${cite(m.paper, m.section, m.page)}\n${m.text}`).join("\n\n");
  }
  function buildMessages(question, route, ctx) {
    const note = ctx.note ? `\n语料备注：${ctx.note}` : "";
    const user = `问题：${question}\n路由：${route.label}（${route.why}）${note}\n\n` +
      `材料：\n${renderMaterials(ctx.materials) || "（无可用材料）"}\n\n请按系统规则回答。`;
    return [{ role: "system", content: CORE.qa.system_prompt }, { role: "user", content: user }];
  }

  function parseCitations(answer, mats) {
    const key = (p, s, pg) => `${p}\u0001${s || ""}\u0001${pg == null ? "" : pg}`;
    const knownList = mats.map(m => [m.paper, m.section || "", m.page == null ? null : m.page]);
    const known = new Set(knownList.map(([p, s, pg]) => key(p, s, pg)));
    const knownPapers = new Set(mats.map(m => m.paper));
    const cites = [], bad = [];
    const re = /\[(\d{4})-([A-E])-(\d{3,4})([^\]]*)\]/g;
    let m;
    while ((m = re.exec(answer)) !== null) {
      const pid = `${m[1]}-${m[2]}-${m[3]}`;
      const tail = m[4] || "";
      const sec = tail.match(/§\s*([^｜|]+?)(?=\s*p\.|\s*$)/);
      const pg = tail.match(/p\.\s*(\d+)/);
      const item = { paper: pid, section: sec ? sec[1].trim() : "", page: pg ? parseInt(pg[1], 10) : null };
      (knownPapers.has(pid) ? cites : bad).push(item);
    }
    const dedup = [], seen = new Set();
    for (const c of cites) {
      const kk = key(c.paper, c.section, c.page);
      if (seen.has(kk)) continue;
      seen.add(kk);
      c.verified = known.has(kk) || knownList.some(([p, s, pg]) =>
        c.paper === p && (!c.section || c.section === s) && (c.page == null || c.page === pg));
      dedup.push(c);
    }
    return { citations: dedup, unknown_papers: [...new Set(bad.map(b => b.paper))].sort() };
  }

  function synthesizeOffline(question, route, ctx, cards) {
    const mats = ctx.materials || [];
    if (!mats.length) {
      const note = ctx.note || "当前 30 篇语料未覆盖该年份或题号";
      return `**语料缺失**：${note}。\n\n当前知识库严格基于已核验的 30 篇国赛获奖论文回答，不使用外部常识编造结论。`;
    }
    const byId = Object.fromEntries(cards.map(c => [c.id, c]));
    const kind = route.kind || "detail";
    const lines = [];

    if (kind === "locate" || kind === "compare") {
      const pids = [];
      for (const m of mats) if (byId[m.paper] && !pids.includes(m.paper)) pids.push(m.paper);
      const secBy = {};
      for (const m of mats) if (m.kind === "section" && !(m.paper in secBy)) secBy[m.paper] = [m.section, m.page];
      lines.push(`库内共命中 **${pids.length} 篇** 同题/目标获奖论文，核心建模路线对照如下：`, "");
      for (const pid of pids) {
        const c = byId[pid];
        const s = secBy[pid];
        const ct = s ? cite(pid, s[0], s[1]) : cite(pid, "卡片字段", null);
        lines.push(`### ${pid}《${c.paper_title || c.problem_title || ""}》 ${ct}`);
        lines.push(`- **模型族**：${(c.families || []).join("、") || "未标注"} ｜ **全文核心算法**：${(c.algorithms || []).join("、") || "—"}`);
        for (const sp of c.subproblems || []) {
          lines.push(`- **问题 ${sp.no}**（${sp.question || ""}）：模型=${(sp.models || []).join("、") || "—"}；算法=${(sp.algorithms || []).join("、") || "—"} ${cite(pid, "卡片字段", null)}`);
        }
        const note = strip((c.review || {}).notes);
        if (note) lines.push(`- **路线差异与亮点**：${note}`);
        lines.push("");
      }
      return strip(lines.join("\n"));
    }

    if (kind === "aggregate") {
      const stats = mats.find(m => m.kind === "stats");
      const chunkMats = mats.filter(m => m.kind === "chunk");
      const cardMats = mats.filter(m => m.kind === "card");
      lines.push(`**语料统计结论**：在已核验语料的「${route.category || ""}」题型（共 ${cardMats.length} 篇）中，主流方法组合如下：`);
      if (stats) for (const ln of stats.text.split("\n").slice(1, 4)) lines.push(`- ${ln}`);
      lines.push("", "**代表性获奖论文具体做法**：");
      for (const cm of cardMats.slice(0, 5)) {
        const c = byId[cm.paper];
        if (!c) continue;
        const sps = (c.subproblems || []).slice(0, 3).map(sp =>
          `问题${sp.no}用${(sp.models || []).slice(0, 2).join("/") || "模型"}+${(sp.algorithms || []).slice(0, 2).join("/") || "算法"}`).join("；");
        lines.push(`- **${c.id}**（${c.problem_title || ""}）：${sps} ${cite(c.id, "卡片字段", null)}`);
      }
      if (chunkMats.length) {
        lines.push("", "**原文细节摘录**：");
        for (const ch of chunkMats.slice(0, 3)) {
          lines.push(`- ${ch.text.replace(/\s+/g, " ").slice(0, 150)}… ${cite(ch.paper, ch.section, ch.page)}`);
        }
      }
      return strip(lines.join("\n"));
    }

    lines.push(`跨论文检索共定位到 **${mats.length} 条** 最相关原文证据片段：`, "");
    for (const m of mats) {
      const pt = (byId[m.paper] || {}).problem_title || "";
      const prefix = pt ? `**${m.paper}**（${pt}）` : `**${m.paper}**`;
      lines.push(`- ${prefix}：${m.text.replace(/\s+/g, " ").slice(0, 180)}… ${cite(m.paper, m.section, m.page)}`);
    }
    return strip(lines.join("\n"));
  }

  /* ---------- 浏览器直连 OpenAI 兼容接口（可选） ---------- */
  async function chatLLM(messages, cfg, { temperature = 0, maxTokens = 1600 } = {}) {
    let url = cfg.base_url.replace(/\/+$/, "");
    if (!url.endsWith("/chat/completions")) url += "/chat/completions";
    const t0 = performance.now();
    let r;
    try {
      r = await root.fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${cfg.api_key}` },
        body: JSON.stringify({ model: cfg.model, messages, temperature, max_tokens: maxTokens }),
      });
    } catch (e) {
      throw new Error("模型调用失败：浏览器无法连接该服务（可能被服务商跨域策略拦截或网络不可达）。核心功能不受影响，可取消模型配置继续使用离线模式。");
    }
    const text = await r.text();
    if (!r.ok) throw new Error(`模型调用失败：HTTP ${r.status} ${text.slice(0, 300)}`);
    let data;
    try { data = JSON.parse(text); } catch (_) { throw new Error(`模型返回格式异常：${text.slice(0, 200)}`); }
    const content = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
    if (content == null) throw new Error(`模型返回格式异常：${text.slice(0, 200)}`);
    return { text: content, model: data.model || cfg.model, ms: Math.round(performance.now() - t0), usage: data.usage || {} };
  }
  const validCfg = cfg => cfg && cfg.base_url && cfg.api_key && cfg.model;

  async function answer(question, route, llmCfg) {
    const t0 = performance.now();
    const cards = CORE.cards;
    const r = route || routeQuestion(question);
    const ctx = await buildContext(question, r, cards);
    const messages = buildMessages(question, r, ctx);
    let ansText, llm, offline = false;
    if (validCfg(llmCfg)) {
      const rep = await chatLLM(messages, llmCfg);
      ansText = strip(rep.text);
      llm = { model: rep.model, ms: rep.ms, usage: rep.usage, temperature: 0, max_tokens: 1600 };
    } else {
      offline = true;
      ansText = synthesizeOffline(question, r, ctx, cards);
      llm = { model: "离线结构化速答（未配置 API Key）", ms: 0, usage: {}, temperature: 0, max_tokens: 0 };
    }
    const res = {
      question, route: r, answer: ansText, offline_mode: offline,
      materials: ctx.materials.map(m => ({ paper: m.paper, section: m.section, page: m.page, kind: m.kind })),
      evidence: ctx.materials.map(m => ({ ref: cite(m.paper, m.section, m.page), text: m.text })),
      note: ctx.note || "", llm, prompt_sha: "static",
      total_ms: Math.round(performance.now() - t0),
    };
    Object.assign(res, parseCitations(ansText, ctx.materials));
    res.corpus_missing = ansText.includes("语料缺失");
    return res;
  }

  /* ---------- 破题向导（对齐 src/blueprint.py） ---------- */
  const CN_NUM = { "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6 };
  const SUBQ_PAT = new RegExp(
    String.raw`(?:^|\n)\s*(?:[-*•]\s*)?` +
    String.raw`(?:` +
    String.raw`(?:问题|任务|小问|阶段)\s*([一二三四五六1-6])\s*[：:、.．\s]` +
    String.raw`|第\s*([一二三四五六1-6])\s*问\s*[：:、.．\s]` +
    String.raw`|[（(]\s*([1-6一二三四五六])\s*[)）]\s*` +
    String.raw`)` +
    String.raw`([^\n]+(?:\n(?!\s*(?:[-*•]\s*)?(?:(?:问题|任务|小问|阶段)\s*[一二三四五六1-6]|第\s*[一二三四五六1-6]\s*问|[（(]\s*[1-6一二三四五六]\s*[)）]))[^\n]+)*)`,
    "g");
  const toNo = (tok, fb) => { tok = tok.trim(); return /^\d+$/.test(tok) ? parseInt(tok, 10) : (CN_NUM[tok] || fb); };

  function cardDoc(c) {
    const rv = c.review || {};
    const sps = (c.subproblems || []).map(sp =>
      `${sp.question || ""} ${(sp.models || []).join(" ")} ${(sp.algorithms || []).join(" ")}`).join(" ");
    return [
      c.id || "",
      (c.problem_title || "").repeat(2),
      (c.paper_title || "").repeat(2),
      (c.category || "").repeat(2),
      (c.families || []).join(" ").repeat(2),
      (c.techniques || []).join(" "),
      (c.algorithms || []).join(" ").repeat(2),
      sps.repeat(2),
      rv.category_basis || "",
      rv.notes || "",
      (c.abstract || "").slice(0, 1200),
    ].join(" ");
  }
  function cardBM25() {
    if (!CARD_BM25) CARD_BM25 = new BM25(CORE.cards.map(cardDoc));
    return CARD_BM25;
  }

  function parseProblem(text, categoryHint = "", traitsHint = null) {
    const B = CORE.blueprint;
    const raw = strip(text);
    const lines = raw.split(/\r\n|\r|\n/).map(s => s.trim()).filter(Boolean);
    const first = lines.length ? lines[0].replace(/^#+\s*/, "") : "新赛题破题分析";
    let title;
    if (first.length <= 36 && lines.length > 1 && !/^(问题|任务|第[一二三123]问)/.test(first)) title = first;
    else title = first.split(/[。；！？\n]/)[0].slice(0, 34) + (first.length > 34 ? "…" : "");
    const tl = raw.toLowerCase();

    const catScores = {};
    for (const cat of CORE.taxonomy.categories) {
      const kws = new Set([...(CORE.taxonomy.category_keywords[cat] || []), ...(B.category_extra_keywords[cat] || [])]);
      let s = 0;
      for (const kw of kws) if (tl.includes(kw.toLowerCase())) s += kw.length >= 3 ? 1.4 : 1.0;
      catScores[cat] = round(s, 2);
    }
    if (categoryHint && CORE.taxonomy.categories.includes(categoryHint)) {
      catScores[categoryHint] = round((catScores[categoryHint] || 0) + 6.0, 2);
    }
    const ranked = Object.entries(catScores).sort((a, b) => b[1] - a[1]);
    const primary = ranked.length && ranked[0][1] > 0 ? ranked[0][0] : "优化调度";
    const secondary = ranked.length > 1 && ranked[1][1] >= Math.max(2.0, ranked[0][1] * 0.45) ? ranked[1][0] : null;

    const traits = [];
    for (const [tn, kws] of Object.entries(B.trait_keywords)) {
      if (kws.some(k => tl.includes(k.toLowerCase()))) traits.push(tn);
    }
    for (const th of traitsHint || []) if (th in B.trait_keywords && !traits.includes(th)) traits.push(th);
    if (!traits.length) traits.push("离散规划与排程");

    const subquestions = [];
    let idx = 0;
    for (const m of raw.matchAll(SUBQ_PAT)) {
      idx += 1;
      const tok = m[1] || m[2] || m[3] || String(idx);
      const body = m[4].replace(/\s+/g, " ").trim();
      if (body.length >= 6) subquestions.push({ no: toNo(tok, idx), text: body.slice(0, 320) });
    }
    let auto = false;
    if (!subquestions.length) {
      auto = true;
      const tpls = B.default_decomposition[primary] || B.default_decomposition["优化调度"];
      tpls.forEach((t, i) => subquestions.push({ no: i + 1, text: t.replace(/^问题[一二三四]：/, "") }));
    }

    const termSet = new Set();
    for (const kws of [...Object.values(B.trait_keywords), ...Object.values(B.category_extra_keywords)]) {
      for (const kw of kws) if (kw.length >= 2 && tl.includes(kw.toLowerCase())) termSet.add(kw);
    }
    const keywords = [...termSet].sort((a, b) => (b.length - a.length) || cmpStr(a, b)).slice(0, 12);

    return {
      title, raw_text: raw, primary_category: primary, secondary_category: secondary,
      category_scores: ranked.filter(([, v]) => v > 0).slice(0, 4).map(([category, score]) => ({ category, score })),
      traits, keywords, subquestions, auto_decomposed: auto,
    };
  }

  function explainCardMatch(parsed, card) {
    const reasons = [];
    if (card.category === parsed.primary_category) reasons.push(`同属「${card.category}」主力题型`);
    else if (parsed.secondary_category && card.category === parsed.secondary_category) reasons.push(`覆盖交叉题型「${card.category}」`);
    const blob = cardDoc(card).toLowerCase();
    const shared = parsed.keywords.filter(k => blob.includes(k.toLowerCase())).slice(0, 4);
    if (shared.length) reasons.push("共同特征词：" + shared.join("、"));
    const fams = (card.families || []).slice(0, 2);
    if (fams.length) reasons.push("可迁移模型族：" + fams.join(" + "));
    return reasons.join("；") || "问题阶段结构与求解链路高度相似";
  }

  function matchPrecedents(parsed, cards, chunks) {
    const q = parsed.raw_text;
    const cScores = cardBM25().scores(q);
    const boost = new Set();
    const T = parsed.traits;
    if (T.includes("评价赋权与分级")) boost.add("综合评价/赋权");
    if (T.includes("离散规划与排程")) ["单目标数学规划", "多目标规划", "图论/网络优化"].forEach(x => boost.add(x));
    if (T.includes("多阶段动态决策")) ["动态规划/多阶段决策", "博弈论/机制设计"].forEach(x => boost.add(x));
    if (T.includes("随机不确定与鲁棒")) ["随机规划", "蒙特卡洛/仿真", "随机过程/马尔可夫"].forEach(x => boost.add(x));
    if (T.includes("时序预测与外推")) boost.add("时间序列预测");
    if (T.includes("空间几何与覆盖")) boost.add("几何建模");
    if (T.includes("统计分群与挖掘")) ["聚类分析", "机器学习/集成学习", "统计回归", "关联规则"].forEach(x => boost.add(x));
    if (T.includes("多目标权衡")) boost.add("多目标规划");

    const chRank = top(chunkBM25().scores(q), 80);
    const bonus = new Map(), bestChunk = {};
    chRank.slice(0, 50).forEach((i, pos) => {
      const ch = chunks[i];
      inc(bonus, ch.paper, 1.0 / (15 + pos));
      if (!(ch.paper in bestChunk)) bestChunk[ch.paper] = ch;
    });

    const mx = Math.max(...cScores);
    const maxCs = cScores.length && mx > 0 ? mx : 1.0;
    const scored = cards.map((c, i) => {
      const norm = cScores[i] / maxCs;
      const catB = c.category === parsed.primary_category ? 0.30 : (c.category === parsed.secondary_category ? 0.16 : 0.0);
      const overlap = (c.families || []).filter((f, j, arr) => arr.indexOf(f) === j && boost.has(f)).length;
      const famB = Math.min(0.24, 0.08 * overlap);
      const chkB = Math.min(0.30, (bonus.get(c.id) || 0) * 1.8);
      const best = bestChunk[c.id];
      return {
        card: c,
        score: round(norm * 0.55 + catB + famB + chkB, 4),
        why: explainCardMatch(parsed, c),
        best_chunk: best ? { section: best.title, page: best.page, snippet: best.text.slice(0, 180) } : null,
      };
    });
    scored.sort((a, b) => b.score - a.score);

    const byGroup = new Map();
    for (const it of scored) {
      const gid = `${it.card.year}-${it.card.letter}`;
      if (!byGroup.has(gid)) byGroup.set(gid, []);
      byGroup.get(gid).push(it);
    }
    const groupList = [];
    for (const [gid, items] of byGroup) {
      const avg = items.slice(0, 2).reduce((a, x) => a + x.score, 0) / Math.min(items.length, 2);
      const c0 = items[0].card;
      const famCnt = new Map();
      for (const x of items) for (const f of x.card.families || []) inc(famCnt, f);
      const routes = items.slice(0, 4).map(x => {
        const cx = x.card;
        const spM = [];
        for (const sp of (cx.subproblems || []).slice(0, 2)) for (const m of (sp.models || []).slice(0, 1)) spM.push(m);
        const core = [...new Set([...spM, ...(cx.algorithms || []).slice(0, 3)])].slice(0, 3);
        const rawNote = strip((cx.review || {}).notes);
        const shortNote = rawNote.length <= 130 ? rawNote : rawNote.slice(0, 128).replace(/[，；、 ]+$/, "") + "…";
        return { id: cx.id, paper_title: cx.paper_title || "", core: core.join(" + ") || (cx.families || []).slice(0, 2).join("、"), note: shortNote };
      });
      groupList.push({
        group_id: gid, problem_title: c0.problem_title || "", category: c0.category || "",
        paper_count: items.length, score: round(avg, 3),
        top_families: mostCommon(famCnt, 4).map(([k]) => k), why: items[0].why, papers: routes,
      });
    }
    groupList.sort((a, b) => b.score - a.score);

    const topPapers = scored.slice(0, 6).map(it => {
      const c = it.card;
      return {
        id: c.id, year: c.year, problem_title: c.problem_title || "", paper_title: c.paper_title || "",
        category: c.category || "", families: c.families || [], techniques: c.techniques || [],
        algorithms: c.algorithms || [], score: round(it.score, 3), why: it.why,
        coach_note: (c.review || {}).notes || "", best_chunk: it.best_chunk,
      };
    });

    const catCount = cards.filter(c => c.category === parsed.primary_category).length;
    const gap = catCount === 0
      ? `语料覆盖提示：当前 30 篇已核验语料中「${parsed.primary_category}」专类论文为 0 篇。系统已自动退化检索库内含相似交叉方法（随机模拟、几何推导、优化反演）的获奖论文供方法级参考，物理控制方程/专有分布推导请结合教材补充。`
      : "";
    return { scored_cards: scored, problem_groups: groupList.slice(0, 4), top_papers: topPapers, gap_warning: gap };
  }

  function spIndex(cards) {
    if (!SP_INDEX) {
      const hist = [], docs = [];
      for (const c of cards) {
        for (const sp of c.subproblems || []) {
          hist.push({
            paper: c.id, problem_title: c.problem_title || "", category: c.category || "",
            no: parseInt(sp.no || 1, 10) || 1, question: sp.question || "",
            models: sp.models || [], algorithms: sp.algorithms || [], families: c.families || [],
            coach_note: (c.review || {}).notes || "",
          });
          docs.push(`${sp.question || ""} ${(sp.models || []).join(" ")} ${(sp.algorithms || []).join(" ")} ${c.category || ""} ${(c.families || []).join(" ")}`);
        }
      }
      SP_INDEX = { hist, bm25: new BM25(docs) };
    }
    return SP_INDEX;
  }

  function sortByCountThenName(map) {
    return [...map.entries()].sort((a, b) => (b[1].length - a[1].length) || cmpStr(a[0], b[0]));
  }

  function buildSubproblemPlan(parsed, matched, cards, chunks) {
    const { hist, bm25 } = spIndex(cards);
    const cardScore = {};
    for (const x of matched.scored_cards) cardScore[x.card.id] = x.score;
    const cbm = chunkBM25();
    return parsed.subquestions.map(u => {
      const query = `${u.text} ${parsed.keywords.slice(0, 5).join(" ")}`;
      const s = bm25.scores(query);
      const mx = Math.max(...s);
      const maxBm = s.length && mx > 0 ? mx : 1.0;
      const ranked = hist.map((e, i) => {
        const stage = e.no === u.no ? 0.14 : (Math.abs(e.no - u.no) === 1 ? 0.06 : 0.0);
        return [(s[i] / maxBm) * 0.52 + (cardScore[e.paper] || 0) * 0.34 + stage, e];
      });
      ranked.sort((a, b) => b[0] - a[0]);
      const topSp = [], seenP = new Set();
      for (const [, e] of ranked) {
        if (seenP.has(e.paper)) continue;
        seenP.add(e.paper);
        topSp.push(e);
        if (topSp.length >= 6) break;
      }
      const famCnt = new Map(), modCnt = new Map(), algCnt = new Map();
      const add = (map, k, p) => { if (!k) return; if (!map.has(k)) map.set(k, []); if (!map.get(k).includes(p)) map.get(k).push(p); };
      for (const e of topSp) {
        for (const f of e.families.slice(0, 2)) add(famCnt, f, e.paper);
        for (const m of e.models) add(modCnt, m.replace(/\s+/g, ""), e.paper);
        for (const a of e.algorithms) add(algCnt, a.replace(/\s+/g, ""), e.paper);
      }
      const sFams = sortByCountThenName(famCnt).slice(0, 3);
      const sMods = sortByCountThenName(modCnt).slice(0, 4);
      const sAlgs = sortByCountThenName(algCnt).slice(0, 4);
      const keys = arr => arr.map(([k]) => k);

      const baseMods = keys(sMods.slice(0, 2)).length ? keys(sMods.slice(0, 2)) : keys(sFams.slice(0, 1));
      const baseAlgs = keys(sAlgs.slice(0, 2));
      let basePapers = [];
      if (topSp.length) {
        const set = new Set();
        for (const [, ps] of sMods.slice(0, 2)) for (const p of ps.slice(0, 2)) set.add(p);
        set.add(topSp[0].paper);
        basePapers = [...set].sort(cmpStr).slice(0, 3);
      }
      const advModsRaw = keys(sMods.slice(2, 4)).length ? keys(sMods.slice(2, 4)) : keys(sFams.slice(1, 3));
      const advAlgs = keys(sAlgs.slice(2, 4)).length ? keys(sAlgs.slice(2, 4)) : keys(sAlgs.slice(0, 2));
      const advTip = (topSp.find(e => (e.coach_note || "").length >= 18) || {}).coach_note || "";
      const advPapers = topSp.slice(1, 4).map(e => e.paper);
      const advMods = advModsRaw.length ? advModsRaw : baseMods;

      const evIdx = distinctPapers(top(cbm.scores(query), 40), chunks, 2);
      return {
        no: u.no,
        question: u.text,
        recommended_families: sFams.map(([name, papers]) => ({ name, papers })),
        baseline_route: {
          models: baseMods, algorithms: baseAlgs, papers: basePapers,
          summary: `优先建立${baseMods.join(" / ") || "标准数学模型"}，配合${baseAlgs.join(" + ") || "精确/数值算法"}给出可复现基准解`,
        },
        advanced_route: {
          models: advMods, algorithms: advAlgs, papers: advPapers.length ? advPapers : basePapers,
          summary: `可对比引入${advMods.join(" / ")}与${advAlgs.join(" + ") || "启发式/仿真互证"}做双路线对照`,
          coach_insight: advTip.slice(0, 160),
        },
        precedents: topSp.slice(0, 3).map(e => ({
          paper: e.paper, sub_no: e.no, problem_title: e.problem_title, question: e.question,
          models: e.models, algorithms: e.algorithms,
        })),
        evidence: evIdx.map(i => ({ paper: chunks[i].paper, section: chunks[i].title, page: chunks[i].page, text: chunks[i].text.slice(0, 220) })),
      };
    });
  }

  function buildQualityGuards(parsed, matched, subPlans, chunks) {
    const B = CORE.blueprint;
    const topIds = new Set(matched.top_papers.map(p => p.id));
    const sensQuery = `灵敏度分析 稳健性检验 误差分析 参数扰动 ${parsed.primary_category}`;
    const ranks = top(chunkBM25().scores(sensQuery), 60);
    const preferred = ranks.filter(i => topIds.has(chunks[i].paper) && /灵敏度|稳健|误差|检验|扰动|仿真/.test(chunks[i].title + chunks[i].text));
    const fallback = ranks.filter(i => /灵敏度|稳健|误差|检验/.test(chunks[i].title + chunks[i].text));
    const picked = distinctPapers([...preferred, ...fallback], chunks, 3);
    const sens = picked.map(i => ({ paper: chunks[i].paper, section: chunks[i].title, page: chunks[i].page, snippet: chunks[i].text.slice(0, 200) }));

    const absLines = [
      `【总括段】针对「${parsed.title}」，本文围绕${parsed.traits.slice(0, 3).join("、")}等核心矛盾，依次建立了` +
      subPlans.slice(0, 3).map(sp => (sp.baseline_route.models.length ? sp.baseline_route.models[0] : `问题${sp.no}模型`)).join("、") +
      "，完成了从基准求解到稳健性验证的闭环分析。",
    ];
    for (const sp of subPlans) {
      const mStr = sp.baseline_route.models.slice(0, 2).join("与") || "核心数学模型";
      const aStr = sp.baseline_route.algorithms.slice(0, 2).join("、") || "数值求解算法";
      absLines.push(`【针对问题 ${sp.no}】首先（交代预处理/几何或机理简化假设），建立 ${mStr}，采用 ${aStr} 编程求解，得到关键量化结果：【务必填入具体数值/最优指标/方案表编号】。`);
    }
    absLines.push("【检验与推广段】最后，对关键外生参数（如步长/权重/损耗率/需求波动 ±5%~10%）开展灵敏度分析与双方法交叉验证，给出结论保持稳定的参数区间，证明模型具有较强鲁棒性与工程实用价值。");

    const P = B.category_pitfalls;
    const pitfalls = [...(P[parsed.primary_category] || P["优化调度"])];
    if (parsed.secondary_category && P[parsed.secondary_category]) pitfalls.push(P[parsed.secondary_category][0]);
    return { pitfalls, sensitivity_examples: sens, abstract_template: absLines, team_schedule: B.team_schedule };
  }

  function renderMarkdown(plan) {
    const p = plan.parsed, m = plan.matched, g = plan.guards;
    const L = [
      `# 《${p.title}》参赛破题与建模方案提纲`, "",
      `- 生成时间：${plan.generated_at}`,
      `- 识别主类：**${p.primary_category}**` + (p.secondary_category ? `（交叉题型：**${p.secondary_category}**）` : ""),
      `- 问题特征：${p.traits.join(" / ")}`,
      "- 知识库依据：CUMCM 30 篇已核验获奖论文卡片 + 1,909 个页码级原文知识块", "",
    ];
    if (m.gap_warning) L.push(`> ⚠️ ${m.gap_warning}`, "");
    L.push("## 一、最相似历年国赛真题对标（同题多解视野）", "");
    for (const grp of m.problem_groups) {
      L.push(`### ${grp.group_id} 《${grp.problem_title}》（库内 ${grp.paper_count} 篇获奖范文 · ${grp.category}）`);
      L.push(`- **迁移理由**：${grp.why}`);
      for (const rp of grp.papers) L.push(`  - \`${rp.id}\`：${rp.core}${rp.note ? ` —— *${rp.note}*` : ""}`);
      L.push("");
    }
    L.push("## 二、分问建模路线推荐（保底方案 vs 冲奖进阶）", "");
    if (p.auto_decomposed) L.push("> 注：输入文本未显式标出“问题一/二/三”，系统已按国赛标准递进结构自动拆解为三阶段。", "");
    for (const sp of plan.subproblem_plans) {
      L.push(`### 问题 ${sp.no}：${sp.question}`);
      const fams = sp.recommended_families.map(x => `${x.name}（${x.papers.slice(0, 2).join(", ")}）`).join("、");
      if (fams) L.push(`- **推荐模型族**：${fams}`);
      const br = sp.baseline_route, ar = sp.advanced_route;
      L.push(`- **稳健保底路线**：${br.summary} ` + br.papers.map(pid => `\`[${pid}]\``).join(" "));
      L.push(`- **冲奖进阶路线**：${ar.summary} ` + ar.papers.map(pid => `\`[${pid}]\``).join(" "));
      if (ar.coach_insight) L.push(`  - 💡 **获奖范文拆解提示**：${ar.coach_insight}`);
      if (sp.precedents.length) {
        L.push("- **对标历史子问题**：");
        for (const pr of sp.precedents) {
          L.push(`  - \`[${pr.paper} 问题${pr.sub_no}]\` ${pr.question} → 模型：${pr.models.join("、") || "—"} ｜ 算法：${pr.algorithms.join("、") || "—"}`);
        }
      }
      for (const ev of sp.evidence) L.push(`- **原文证据** ${cite(ev.paper, ev.section, ev.page)}：${ev.text.slice(0, 140)}…`);
      L.push("");
    }
    const hasLLM = Boolean(plan.llm_custom && plan.llm_custom.answer);
    if (hasLLM) {
      L.push("## 三、AI 针对本题的深度定制建模方案", "",
        `> 生成模型：\`${plan.llm_custom.model || ""}\`（严格限定基于上述召回卡片与原文片段生成）`, "",
        plan.llm_custom.answer, "");
    }
    const [s1, s2, s3] = hasLLM ? ["四", "五", "六"] : ["三", "四", "五"];
    L.push(`## ${s1}、灵敏度检验套路与防失分红线`, "", "### 常见失分预警");
    for (const pf of g.pitfalls) L.push(`- ${pf}`);
    L.push("", "### 获奖论文检验写法参考");
    for (const se of g.sensitivity_examples) L.push(`- ${cite(se.paper, se.section, se.page)}：${se.snippet}…`);
    L.push("", `## ${s2}、国赛高分摘要写作骨架（直接填空打磨）`, "");
    for (const ln of g.abstract_template) L.push(`- ${ln}`);
    L.push("", `## ${s3}、72 小时三人队协同时间表`, "", "| 阶段 | 建模手 | 编程手 | 写作手 |", "|---|---|---|---|");
    for (const row of g.team_schedule) L.push(`| ${row.window} | ${row.modeling} | ${row.coding} | ${row.writing} |`);
    L.push("");
    return L.join("\n");
  }

  async function enhanceWithLLM(plan, cfg) {
    const byId = Object.fromEntries(CORE.cards.map(c => [c.id, c]));
    const mats = [];
    for (const tp of plan.matched.top_papers.slice(0, 5)) {
      const c = byId[tp.id];
      if (!c) continue;
      const sps = (c.subproblems || []).map(sp =>
        `  问题${sp.no}：${sp.question || ""}｜模型=${(sp.models || []).join("、")}｜算法=${(sp.algorithms || []).join("、")}`).join("\n");
      const txt = `赛题：${c.problem_title || ""}｜题名：${c.paper_title || ""}｜题型：${c.category || ""}\n模型族：${(c.families || []).join("、")}\n${sps}\n专家点评：${(c.review || {}).notes || ""}`;
      mats.push({ n: mats.length + 1, paper: c.id, section: "卡片字段", page: null, text: txt });
    }
    const seen = new Set();
    for (const sp of plan.subproblem_plans) {
      for (const ev of sp.evidence) {
        const k = `${ev.paper}|${ev.section}|${ev.page}`;
        if (seen.has(k)) continue;
        seen.add(k);
        mats.push({ n: mats.length + 1, paper: ev.paper, section: ev.section, page: ev.page, text: ev.text });
      }
    }
    for (const se of plan.guards.sensitivity_examples.slice(0, 2)) {
      const k = `${se.paper}|${se.section}|${se.page}`;
      if (seen.has(k)) continue;
      seen.add(k);
      mats.push({ n: mats.length + 1, paper: se.paper, section: se.section, page: se.page, text: se.snippet });
    }
    const matStr = mats.map(m => `【材料 ${m.n}】${cite(m.paper, m.section, m.page)}\n${m.text}`).join("\n\n");
    const user = `【新赛题描述】\n${plan.parsed.raw_text}\n\n【系统结构化识别】主类=${plan.parsed.primary_category}，特征=${plan.parsed.traits.join("、")}\n\n【对标获奖论文卡片与原文材料】\n${matStr}\n\n请按系统规则输出针对本题的深度定制建模方案。`;
    const rep = await chatLLM([{ role: "system", content: CORE.blueprint.system_prompt }, { role: "user", content: user }], cfg, { maxTokens: 1500 });
    const cites = parseCitations(rep.text, mats);
    return { answer: strip(rep.text), model: rep.model, ms: rep.ms, citations: cites.citations, unknown_papers: cites.unknown_papers };
  }

  async function generateBlueprint(text, { category = "", traits = null, useLLM = false, llmCfg = null } = {}) {
    const t0 = performance.now();
    await ensureCore();
    await ensureChunks();
    const cards = CORE.cards;
    const parsed = parseProblem(text, category, traits);
    const matched = matchPrecedents(parsed, cards, CHUNKS);
    const subPlans = buildSubproblemPlan(parsed, matched, cards, CHUNKS);
    const guards = buildQualityGuards(parsed, matched, subPlans, CHUNKS);
    const plan = {
      parsed,
      matched: { problem_groups: matched.problem_groups, top_papers: matched.top_papers, gap_warning: matched.gap_warning },
      subproblem_plans: subPlans, guards, llm_custom: null, generated_at: nowISO(),
    };
    if (useLLM) {
      if (!validCfg(llmCfg)) throw new Error("开启 AI 深度定制需要先在右上角「模型设置」填写 Base URL、Model 与 API Key");
      plan.llm_custom = await enhanceWithLLM(plan, llmCfg);
    }
    plan.markdown = renderMarkdown(plan);
    plan.total_ms = Math.round(performance.now() - t0);
    return plan;
  }

  /* ---------- 模拟 REST 路由：让 app.js 在静态站点上零改动运行 ---------- */
  async function handle(path, opts = {}) {
    await ensureCore();
    const u = new URL(path, "http://kb.local");
    const p = u.pathname;
    const qs = u.searchParams;
    const body = opts.body ? JSON.parse(opts.body) : {};

    if (p === "/api/health") return { ok: true, static: true };
    if (p === "/api/llm-status") return { env_configured: false, env_model: "", env_base_url: "", static: true };
    if (p === "/api/overview") return CORE.overview;
    if (p === "/api/papers") return CORE.papers;
    if (p.startsWith("/api/paper/")) return paperDetail(decodeURIComponent(p.slice("/api/paper/".length)));
    if (p === "/api/answers") return CORE.answers;
    if (p === "/api/compare") {
      const groups = CORE.compare.groups;
      const sel = qs.get("group") || (groups[0] ? groups[0].group_id : "");
      return { groups, selected: sel, papers: CORE.compare.by_group[sel] || [] };
    }
    if (p === "/api/aggregate") {
      const cat = qs.get("category") || "";
      const d = CORE.aggregates[cat];
      if (!d) throw new Error(`未知题型：${cat}`);
      return d;
    }
    if (p === "/api/search") {
      await ensureChunks();
      const q = strip(qs.get("q"));
      if (!q) throw new Error("请输入检索内容");
      const reqMode = qs.get("mode") || "fuse";
      const perPaper = qs.get("per_paper") !== "false";
      const k = Math.max(1, Math.min(parseInt(qs.get("k") || "8", 10) || 8, 20));
      const pool = perPaper ? 200 : 50;
      const rank = top(chunkBM25().scores(q), pool);
      const fin = perPaper ? distinctPapers(rank, CHUNKS, k) : rank.slice(0, k);
      return {
        q, per_paper: perPaper,
        mode: reqMode === "bm25" ? "bm25" : `bm25（线上版；${reqMode} 语义模式需本地完整版）`,
        results: fin.map(i => ({ paper: CHUNKS[i].paper, section: CHUNKS[i].title, page: CHUNKS[i].page, text: CHUNKS[i].text.slice(0, 1200) })),
      };
    }
    if (p === "/api/blueprint/presets") {
      return { presets: CORE.blueprint.presets, categories: CORE.taxonomy.categories, traits: Object.keys(CORE.blueprint.trait_keywords) };
    }
    if (p === "/api/blueprint") {
      const txt = strip(body.text);
      if (txt.length < 8) throw new Error("请输入至少一句话的新赛题描述或选择上方示例场景");
      if (body.category && !CORE.taxonomy.categories.includes(body.category)) throw new Error(`未知题型：${body.category}`);
      return generateBlueprint(txt, { category: body.category || "", traits: body.traits && body.traits.length ? body.traits : null, useLLM: Boolean(body.use_llm), llmCfg: body.llm_config });
    }
    if (p === "/api/ask") {
      await ensureChunks();
      const q = strip(body.question);
      if (!q) throw new Error("问题不能为空");
      const rt = body.route || "auto";
      if (!["auto", "locate", "aggregate", "compare", "detail"].includes(rt)) throw new Error("route 必须是 auto/locate/aggregate/compare/detail");
      const route = rt === "auto" ? null : forcedRoute(q, rt);
      return answer(q, route, body.llm_config);
    }
    throw new Error(`静态版不支持的接口：${p}`);
  }

  async function warmup() {
    await ensureCore();
    await ensureChunks();
    chunkBM25();
    cardBM25();
    spIndex(CORE.cards);
  }

  const api = {
    handle, warmup, tokenize, BM25, top, distinctPapers, routeQuestion, forcedRoute,
    parseProblem, generateBlueprint, answer, parseCitations, synthesizeOffline,
    _state: () => ({ CORE, CHUNKS }),
  };
  root.KBEngine = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
