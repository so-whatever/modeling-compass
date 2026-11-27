"""参赛提交前自检：python3 tests/check_submission.py

检查项（✗ = 必须修复，! = 提醒）：
1. site/ 静态站点完整（index.html、引擎、数据、30 篇论文详情），体积合理
2. 站点内无本机绝对路径、无 API Key、无未路由的后端依赖
3. 静态版已注入 KB_STATIC 开关，资源均为相对路径
4. 站点数据与当前卡片/知识块一致（改了数据忘记重新导出会报错）
5. 作品帖 / README 中剩余的【待填】项
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
sys.path.insert(0, str(ROOT / "src"))

errors: list[str] = []
warns: list[str] = []
oks: list[str] = []


def check(cond: bool, ok: str, bad: str, warn: bool = False) -> None:
    if cond:
        oks.append(ok)
    else:
        (warns if warn else errors).append(bad)


def main() -> int:
    # 1. 完整性
    need = ["index.html", "app.js", "engine.js", "style.css", "data/core.json", "data/chunks.json"]
    missing = [n for n in need if not (SITE / n).exists()]
    check(not missing, "site/ 必需文件齐全", f"site/ 缺少文件：{missing}（先运行 python3 src/export_static.py）")
    if missing:
        return report()

    papers = list((SITE / "data" / "papers").glob("*.json"))
    check(len(papers) == 30, f"论文详情 {len(papers)}/30", f"论文详情数量异常：{len(papers)}")
    total = sum(p.stat().st_size for p in SITE.rglob("*") if p.is_file())
    check(total < 50 * 1024 * 1024, f"站点体积 {total / 1024 / 1024:.1f} MB", f"站点体积过大：{total / 1024 / 1024:.1f} MB")

    # 2. 隐私与密钥（只查本机用户目录/项目路径；论文原文代码里出现的原作者路径属于公开语料，不算泄露）
    home, root_str = str(Path.home()), str(ROOT)
    leaks, secrets = [], []
    for p in SITE.rglob("*"):
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if home in txt or root_str in txt:
            leaks.append(str(p.relative_to(ROOT)))
        if re.search(r"sk-[A-Za-z0-9]{20,}", txt):
            secrets.append(str(p.relative_to(ROOT)))
    check(not leaks, "站点内无本机绝对路径", f"站点含本机绝对路径：{leaks}")
    check(not secrets, "站点内无 API Key", f"站点疑似含 API Key：{secrets}")

    # 3. 静态模式与相对路径
    html = (SITE / "index.html").read_text(encoding="utf-8")
    check("window.KB_STATIC = true" in html, "已注入静态模式开关", "index.html 未注入 KB_STATIC")
    check('engine.js' in html and html.index("engine.js") < html.index("app.js"),
          "engine.js 在 app.js 之前加载", "engine.js 加载顺序错误")
    check(not re.search(r'(href|src)="/', html), "资源均为相对路径", "index.html 含以 / 开头的绝对资源路径")

    # 4. 数据一致性
    from ask import load_cards
    import qa
    core = json.loads((SITE / "data" / "core.json").read_text(encoding="utf-8"))
    chunks = json.loads((SITE / "data" / "chunks.json").read_text(encoding="utf-8"))
    check(core["cards"] == load_cards(), "站点卡片与当前卡片一致",
          "站点卡片与当前数据不一致：请重新运行 export_static.py")
    check(len(chunks) == len(qa.chunks()), f"知识块 {len(chunks)} 块与本地一致",
          "站点知识块数量与本地不一致：请重新运行 export_static.py")
    for name in ("app.js", "engine.js", "style.css"):
        same = (SITE / name).read_bytes() == (ROOT / "web" / name).read_bytes()
        check(same, f"site/{name} 与 web/ 同步", f"site/{name} 已过期：请重新运行 export_static.py")

    # 5. 待填项
    for doc in ("docs/天池作品帖.md", "README.md"):
        p = ROOT / doc
        if p.exists():
            n = len(re.findall(r"【待填|【部署后填入", p.read_text(encoding="utf-8")))
            check(n == 0, f"{doc} 无待填项", f"{doc} 还有 {n} 处待填（发帖前补齐）", warn=True)
    return report()


def report() -> int:
    for m in oks:
        print(f"  ✓ {m}")
    for m in warns:
        print(f"  ! {m}")
    for m in errors:
        print(f"  ✗ {m}")
    print(f"\n结果：{len(oks)} 项通过，{len(warns)} 项提醒，{len(errors)} 项必须修复")
    print("提醒：Qoder Sites 发布后须把访问策略设为 public，并用无痕窗口打开链接复核。")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
