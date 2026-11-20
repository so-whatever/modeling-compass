"""为每篇解析出的 Markdown 生成紧凑摘要（cue digest），供 LLM 抽卡片用。

输出 data/meta/cues/<stem>.txt：
- 标题、摘要原文、所有标题
- 每个"问题/模型"小节的片段
- 模型算法关键词命中句（带上下文）
- 获奖等级线索
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARSED = ROOT / "data" / "parsed"
OUT = ROOT / "data" / "meta" / "cues"

KEYWORDS = [
    "线性规划", "整数规划", "0-1规划", "01规划", "非线性规划", "多目标", "动态规划",
    "遗传算法", "模拟退火", "粒子群", "蚁群", "禁忌搜索", "差分进化", "贪心", "启发式",
    "层次分析", "AHP", "熵权", "TOPSIS", "模糊综合", "模糊评价", "主成分", "因子分析",
    "聚类", "K-means", "K均值", "判别分析", "逻辑回归", "Logistic", "随机森林", "决策树",
    "XGBoost", "支持向量机", "SVM", "神经网络", "LSTM", "ARIMA", "指数平滑", "灰色预测",
    "GM(1,1)", "多元回归", "线性回归", "回归", "时间序列", "马尔可夫", "蒙特卡洛", "蒙特卡罗",
    "元胞自动机", "仿真", "微分方程", "热传导", "有限差分", "有限元", "差分", "光线追迹",
    "排队论", "图论", "最短路", "网络流", "鲁棒优化", "随机规划", "层次聚类", "ElasticNet",
    "状态转移", "多阶段决策", "动态调度", "调度", "排程", "分支定界", "剪枝", "事件驱动",
    "离散化", "状态空间", "图模型", "随机模拟", "灵敏度", "评价指标", "决策",
]

AWARD_PAT = re.compile(r"(全国|国家)?(一|二|三)等奖|国家(一|二|三)等奖|优秀论文")


def clean(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text


def extract_abstract(text: str) -> str:
    m = re.search(r"摘\s*要\s*[:：]?\s*(.{100,4000}?)(?:关\s*键\s*词|关键词|关键字)", text, re.S)
    if not m:
        m = re.search(r"#{1,3}\s*摘\s*要\s*\n(.{100,4000}?)\n#{1,3}\s", text, re.S)
    return m.group(1).strip() if m else ""


def extract_keywords(text: str) -> str:
    m = re.search(r"关\s*键\s*[词字]\s*[:：;；]?\s*(.{2,200}?)\n", text)
    return m.group(1).strip() if m else ""


def is_toc(line: str) -> bool:
    return bool(re.search(r"(\.\s*){3,}|…{2,}|·{2,}|\s\.\s\.\s\.", line))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for md in sorted(PARSED.glob("*/*/*/*.md")):
        raw = clean(md.read_text(encoding="utf-8", errors="ignore"))
        lines = [l.strip() for l in raw.splitlines() if l.strip() and not is_toc(l.strip())]

        title = next((l.lstrip("# ") for l in lines if l.startswith("# ")), lines[0] if lines else "")
        abstract = extract_abstract(raw)
        keywords = extract_keywords(raw)
        headings = [l for l in lines if re.match(r"^#{1,3} ", l)][:25]

        snippets = []
        for i, line in enumerate(lines):
            if re.search(r"(问题\s*[一二三四五12345]|模型(的)?建立|模型求解|求解方法|算法设计)", line) and len(line) < 40:
                snippets.append(line + "\n" + " ".join(lines[i + 1:i + 4])[:250])
        snippets = snippets[:6]

        hits, seen = [], set()
        for kw in KEYWORDS:
            for m in re.finditer(re.escape(kw), raw):
                s = max(0, m.start() - 50)
                sent = raw[s:m.end() + 70].replace("\n", " ")
                key = re.sub(r"\W", "", sent)[:40]
                if key in seen:
                    continue
                seen.add(key)
                hits.append(f"[{kw}] {sent}")
                if len(hits) >= 18:
                    break
            if len(hits) >= 18:
                break

        award = list({m.group(0) for m in AWARD_PAT.finditer(raw)})

        out = OUT / f"{md.stem}.txt"
        out.write_text(
            f"TITLE: {title}\n\nABSTRACT:\n{abstract[:1500]}\n\n"
            f"KEYWORDS: {keywords}\n\n"
            f"HEADINGS:\n" + "\n".join(headings) + "\n\n"
            f"SECTIONS:\n" + "\n---\n".join(snippets) + "\n\n"
            f"KEYWORD_HITS:\n" + "\n".join(hits) + "\n\n"
            f"AWARD_HINTS: {award}\n",
            encoding="utf-8",
        )
        print(f"cue {md.stem}  abstract={len(abstract)}  hits={len(hits)}  size={out.stat().st_size//1024}KB")


if __name__ == "__main__":
    main()
