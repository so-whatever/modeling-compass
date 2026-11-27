"""下载国赛优秀论文语料，按 manifest.csv 记录来源。

当前 58 篇：2018–2023 原有 30 篇 + 2026-11-20 扩样 28 篇（2019–2025 每个年份×题号至少 1 篇）。
访问 raw.githubusercontent.com 需要本地代理（本机为 http://127.0.0.1:7897）：
  HTTPS_PROXY=http://127.0.0.1:7897 .venv_m2/bin/python src/download_sample.py
category 只是下载阶段的粗分类，最终以卡片 category 为准。
"""
import csv
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = "https://raw.githubusercontent.com/Gaussio/CUMCM_ALL_Promblems-Papers/main"
OUT = ROOT / "data" / "raw"

MANIFEST = [
    # (year, letter, paper_id, category)
    ("2018", "B", "2229", "optimization"),
    ("2018", "B", "4343", "optimization"),
    ("2018", "B", "6453", "optimization"),
    ("2018", "B", "9296", "optimization"),
    ("2018", "C", "0934", "evaluation"),
    ("2018", "C", "1068", "evaluation"),
    ("2018", "C", "4948", "evaluation"),
    ("2019", "C", "044", "evaluation"),
    ("2019", "C", "137", "evaluation"),
    ("2019", "C", "308", "evaluation"),
    ("2020", "B", "1297", "optimization"),
    ("2020", "B", "1385", "optimization"),
    ("2020", "B", "4109", "optimization"),
    ("2020", "B", "5186", "optimization"),
    ("2020", "C", "1367", "evaluation"),
    ("2020", "C", "2409", "evaluation"),
    ("2020", "C", "7093", "evaluation"),
    ("2020", "C", "7108", "evaluation"),
    ("2020", "C", "9714", "evaluation"),
    ("2021", "C", "066", "optimization"),
    ("2021", "C", "085", "optimization"),
    ("2021", "C", "169", "optimization"),
    ("2021", "C", "283", "optimization"),
    ("2021", "D", "017", "optimization"),
    ("2021", "D", "026", "optimization"),
    ("2021", "D", "034", "optimization"),
    ("2022", "E", "014", "optimization"),
    ("2022", "E", "029", "optimization"),
    ("2023", "B", "226", "optimization"),
    ("2023", "B", "311", "optimization"),
    # 扩样：补齐 2019–2025 每个年份×题号（A–E）至少 1 篇
    ("2019", "A", "023", "pending"),
    ("2019", "B", "047", "pending"),
    ("2019", "D", "001", "pending"),
    ("2019", "E", "003", "pending"),
    ("2020", "A", "2736", "pending"),
    ("2020", "D", "2237", "pending"),
    ("2020", "E", "1242", "pending"),
    ("2021", "A", "028", "pending"),
    ("2021", "B", "007", "pending"),
    ("2021", "E", "014", "pending"),
    ("2022", "A", "001", "pending"),
    ("2022", "B", "030", "pending"),
    ("2022", "C", "155", "pending"),
    ("2022", "D", "999", "pending"),
    ("2023", "A", "092", "pending"),
    ("2023", "C", "050", "pending"),
    ("2023", "D", "039", "pending"),
    ("2023", "E", "032", "pending"),
    ("2024", "A", "016", "pending"),
    ("2024", "B", "159", "pending"),
    ("2024", "C", "038", "pending"),
    ("2024", "D", "033", "pending"),
    ("2024", "E", "010", "pending"),
    ("2025", "A", "196", "pending"),
    ("2025", "B", "060", "pending"),
    ("2025", "C", "023", "pending"),
    ("2025", "D", "037", "pending"),
    ("2025", "E", "030", "pending"),
]


def fetch(url: str, dest: Path, retries: int = 3) -> None:
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
                f.write(r.read())
            return
        except Exception as e:
            if attempt == retries:
                raise
            print(f"  retry {attempt}: {e}")
            time.sleep(2 * attempt)


def main() -> None:
    rows = []
    for year, letter, pid, category in MANIFEST:
        name = f"{year}-{letter}-{pid}.pdf"
        rel = f"优秀论文/{year}/{name}"
        url = f"{RAW}/{urllib.parse.quote(rel)}"
        dest = OUT / year / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.stat().st_size > 10_000:
            print(f"skip {name}")
        else:
            fetch(url, dest)
            print(f"ok   {name}  {dest.stat().st_size/1024:.0f} KB")
        rows.append([year, letter, pid, category, str(dest.relative_to(ROOT)), url])

    with open(OUT / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "letter", "paper_id", "category", "path", "source_url"])
        w.writerows(rows)
    print(f"done: {len(rows)} papers")


if __name__ == "__main__":
    main()
