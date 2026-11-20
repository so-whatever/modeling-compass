"""下载 30 篇国赛优秀论文小样本（优化调度类 19 篇 + 评价/决策类 11 篇）。"""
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
