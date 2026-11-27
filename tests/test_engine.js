/* 浏览器端引擎一致性测试：web/engine.js（经 site/ 导出数据）vs Python 后端参考输出。
 *
 * 前置：python3 src/export_static.py && python3 tests/gen_parity.py
 * 运行：node tests/test_engine.js
 */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = fs.existsSync(path.join(process.cwd(), "web", "engine.js"))
  ? process.cwd() : path.resolve(__dirname, "..");
const SITE = path.join(ROOT, "site");

globalThis.fetch = async (url) => {
  const p = path.join(SITE, String(url).split("?")[0]);
  if (!fs.existsSync(p)) return { ok: false, status: 404, json: async () => ({}), text: async () => "" };
  const txt = fs.readFileSync(p, "utf-8");
  return { ok: true, status: 200, json: async () => JSON.parse(txt), text: async () => txt };
};
vm.runInThisContext(fs.readFileSync(path.join(SITE, "engine.js"), "utf-8"), { filename: "engine.js" });
const E = globalThis.KBEngine;
const expected = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "parity_expected.json"), "utf-8"));

let pass = 0, fail = 0;
const fails = [];
function eq(name, a, b) {
  const sa = JSON.stringify(a), sb = JSON.stringify(b);
  if (sa === sb) { pass++; return true; }
  fail++;
  fails.push({ name, js: sa.slice(0, 600), py: sb.slice(0, 600) });
  return false;
}
function stripTime(md) { return md.replace(/^- 生成时间：.*$/m, "- 生成时间：<t>"); }

(async () => {
  const t0 = Date.now();
  await E.warmup();
  const { CHUNKS } = E._state();

  // 1) 路由
  for (const [q, r] of Object.entries(expected.routes)) eq(`route: ${q}`, E.routeQuestion(q), r);

  // 2) 检索
  for (const [q, ids] of Object.entries(expected.searches)) {
    const d = await E.handle(`/api/search?q=${encodeURIComponent(q)}&mode=bm25&per_paper=true&k=8`);
    eq(`search: ${q}`, d.results.map(r => `${r.paper}|${r.section}`), ids);
  }

  // 3) 破题向导（逐字段 + 整份 Markdown）
  for (const [id, b] of Object.entries(expected.blueprints)) {
    const plan = await E.generateBlueprint(b.text, { category: b.category, traits: b.traits });
    const exp = b.digest;
    const got = {
      parsed: Object.fromEntries(["title", "primary_category", "secondary_category", "traits", "keywords",
        "subquestions", "auto_decomposed", "category_scores"].map(k => [k, plan.parsed[k]])),
      groups: plan.matched.problem_groups.map(g => g.group_id),
      top_papers: plan.matched.top_papers.map(p => p.id),
      gap: plan.matched.gap_warning,
      subplans: plan.subproblem_plans.map(sp => ({
        base: sp.baseline_route, adv: sp.advanced_route,
        precedents: sp.precedents.map(p => p.paper), evidence: sp.evidence.map(e => e.paper),
      })),
      sens: plan.guards.sensitivity_examples.map(s => s.paper),
    };
    for (const k of Object.keys(got)) eq(`blueprint ${id}.${k}`, got[k], exp[k]);
    eq(`blueprint ${id}.markdown`, stripTime(plan.markdown), exp.markdown);
  }

  // 4) 离线定位问答（含语料缺失）
  for (const [q, exp] of Object.entries(expected.locates)) {
    const r = await E.handle("/api/ask", { method: "POST", body: JSON.stringify({ question: q, route: "auto" }) });
    eq(`ask.answer: ${q}`, r.answer, exp.answer);
    eq(`ask.citations: ${q}`, r.citations, exp.citations);
    eq(`ask.materials: ${q}`, r.materials, exp.materials);
    eq(`ask.note: ${q}`, r.note, exp.note);
    if (!r.offline_mode) { fail++; fails.push({ name: `offline flag ${q}` }); }
  }

  // 5) 其余静态接口冒烟
  const ov = await E.handle("/api/overview");
  eq("overview.papers", ov.papers, 30);
  eq("overview.chunks", ov.chunks, CHUNKS.length);
  const cmp = await E.handle("/api/compare?group=2020-B");
  eq("compare 2020-B count", cmp.papers.length, 4);
  const pd = await E.handle("/api/paper/2020-B-1385");
  eq("paper detail has sections", pd.all_sections.length > 0, true);
  for (const kind of ["aggregate", "compare", "detail"]) {
    const q = kind === "aggregate" ? "评价与决策类题目一般用什么方法组合？" : kind === "compare" ? "同一道题的不同获奖论文差在哪？" : "哪几篇论文用马尔可夫链处理天气？";
    const r = await E.handle("/api/ask", { method: "POST", body: JSON.stringify({ question: q, route: "auto" }) });
    eq(`ask ${kind} non-empty`, r.answer.length > 50 && r.unknown_papers.length === 0, true);
  }
  let threw = false;
  try { await E.handle("/api/blueprint", { method: "POST", body: JSON.stringify({ text: "短" }) }); } catch (_) { threw = true; }
  eq("blueprint rejects short text", threw, true);

  console.log(`engine parity: ${pass} passed, ${fail} failed  (${Date.now() - t0} ms)`);
  for (const f of fails.slice(0, 12)) {
    console.log(`\n✗ ${f.name}\n  js: ${f.js}\n  py: ${f.py}`);
  }
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
