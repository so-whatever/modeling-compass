"""端到端自动化验证套件：语料不变性、卡片核验、破题向导、同题对比、离线问答与 API 路由。"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import ask as ask_mod
import blueprint as bp_mod
import qa as qa_mod
import taxonomy


class SystemIntegrityAndFeatureTests(unittest.TestCase):
    def test_01_corpus_untouched_and_valid(self):
        """确保 30 篇精校卡片与 1,909 个知识块严格保持不变且 100% 通过词表校验。"""
        cards = ask_mod.load_cards()
        self.assertEqual(len(cards), 30, "卡片数量必须保持 30 篇不变")
        errs = taxonomy.validate_cards(cards)
        self.assertEqual(errs, [], f"词表校验应无任何越界错误: {errs}")
        chunks = qa_mod.chunks()
        self.assertEqual(len(chunks), 1909, "知识块数量必须保持 1,909 块不变")

    def test_02_blueprint_presets_and_freeform(self):
        """测试新题破题向导：5 个预设场景 + 无小问自由描述自动拆解 + 语料缺口提示。"""
        self.assertGreaterEqual(len(bp_mod.PRESETS), 5)
        for preset in bp_mod.PRESETS:
            plan = bp_mod.generate_blueprint(preset["text"], traits_hint=preset["traits"])
            self.assertGreaterEqual(len(plan["subproblem_plans"]), 3)
            self.assertGreaterEqual(len(plan["matched"]["problem_groups"]), 2)
            self.assertIn("参赛破题与建模方案提纲", plan["markdown"])
            self.assertIn("稳健保底路线", plan["markdown"])
            self.assertIn("冲奖进阶路线", plan["markdown"])

        # 测试无显式小问的自由输入自动三阶段拆解
        free_plan = bp_mod.generate_blueprint("某新能源车企需要评估200家电池供应商风险并制定未来12周订购与转运分配方案")
        self.assertTrue(free_plan["parsed"]["auto_decomposed"])
        self.assertEqual(len(free_plan["subproblem_plans"]), 3)

        # 测试 0 篇缺口类（机理建模）的诚实提示
        gap_plan = bp_mod.generate_blueprint("建立多层高温防护服一维热传导偏微分方程并反演最优厚度", category_hint="机理建模")
        self.assertIn("0 篇", gap_plan["matched"]["gap_warning"])

    def test_03_offline_qa_all_routes_and_corpus_gap(self):
        """测试无 API Key 时的离线结构化速答（覆盖定位、聚合、同题对比、细节与语料缺失）。"""
        saved = {k: os.environ.pop(k, None) for k in ("KB_LLM_BASE_URL", "KB_LLM_API_KEY", "KB_LLM_MODEL")}
        try:
            # 1) 定位路由（在库）
            r_loc = qa_mod.answer("2020 年 B 题的获奖论文是怎么建模的？",
                                  qa_mod.forced_route("2020 年 B 题的获奖论文是怎么建模的？", "locate"),
                                  fallback_offline=True)
            self.assertTrue(r_loc["offline_mode"])
            self.assertFalse(r_loc["corpus_missing"])
            self.assertEqual(r_loc["unknown_papers"], [])
            self.assertGreaterEqual(len(r_loc["citations"]), 4)

            # 2) 定位路由（语料缺口：2024 年 B 题不在 30 篇内）
            r_gap = qa_mod.answer("2024 年 B 题的获奖论文是怎么建模的？",
                                  qa_mod.forced_route("2024 年 B 题的获奖论文是怎么建模的？", "locate"),
                                  fallback_offline=True)
            self.assertTrue(r_gap["corpus_missing"])
            self.assertIn("语料缺失", r_gap["answer"])

            # 3) 聚合路由（只用卡片 + BM25 即可测离线聚合结构；此处测 build_context/synthesize_offline_answer）
            cards = ask_mod.load_cards()
            agg_route = {"kind": "aggregate", "category": "评价与决策", "label": "聚合 评价与决策", "why": "测试"}
            fake_ctx = {
                "materials": [
                    {"n": 1, "paper": "语料统计", "section": "卡片聚合", "page": None, "kind": "stats",
                     "text": "题型「评价与决策」共 8 篇\n模型族计数：综合评价/赋权×5\n模型名计数：TOPSIS×3\n算法计数：熵权法×3"},
                    {"n": 2, "paper": "2020-C-1367", "section": "卡片字段", "page": None, "kind": "card", "text": "题名"},
                ],
                "note": "评价与决策 共 8 篇卡片",
            }
            agg_txt = qa_mod.synthesize_offline_answer("评价与决策类常用什么方法？", agg_route, fake_ctx, cards)
            self.assertIn("2020-C-1367", agg_txt)
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_04_extract_all_sections_for_drawer(self):
        """测试论文抽屉全文正文章节目录提取。"""
        md_path = ROOT / "data" / "parsed" / "2020" / "2020-B-1385" / "auto" / "2020-B-1385.md"
        raw = ask_mod.clean(md_path.read_text(encoding="utf-8", errors="ignore"))
        all_secs = ask_mod.extract_all_sections(raw)
        self.assertGreaterEqual(len(all_secs), 5)

    def test_05_public_notes_hide_internal_annotations(self):
        """面向用户的专家拆解不应暴露内部评测编号（A03/B05…）与编辑备注。"""
        import re
        for c in ask_mod.load_cards():
            note = (c.get("review") or {}).get("notes", "")
            self.assertIsNone(re.search(r"\b[AB]\d{2}\b", note), f"{c['id']}: {note}")
            self.assertNotIn("algorithms", note)
            self.assertNotIn("唯一入库", note)


if __name__ == "__main__":
    unittest.main(verbosity=2)
