"""把 data/meta/cards/*.json 合并成 data/meta/cards.json（数组，按 id 排序）。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARDS_DIR = ROOT / "data" / "meta" / "cards"
OUT = ROOT / "data" / "meta" / "cards.json"


def main() -> None:
    cards = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CARDS_DIR.glob("*.json"))]
    ids = [c["id"] for c in cards]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise SystemExit(f"duplicate ids: {dup}")
    OUT.write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"merged {len(cards)} cards -> {OUT}")


if __name__ == "__main__":
    main()
