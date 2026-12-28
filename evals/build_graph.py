"""诗词知识图谱：python evals/build_graph.py，生成 data/graph.json。

- 诗：每首在课本里的位置（册、页），来自 ban-ge/chinese-poetry 的教材页码。多册都有的取最早一次。
- 字义：哪些诗句里的同一个字意思相同，写在 data/senses.txt。
原始数据里的注释归第三方所有，只在本机核对时看过，没有写进图谱。"""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness.feedback import plain, split

HIGH = ["必修上册", "必修下册", "选择性必修上册", "选择性必修中册", "选择性必修下册"]
FROM = {"学而不思则罔": "论语十二章", "三人行": "论语十二章", "守株待兔": "守株待兔", "爱莲说（节选）": "爱莲说", "陈太丘与友期行（节选）": "陈太丘与友期行"}


def term(book):
    """一年级上册是 2，一年级下册是 3，依次往后；高中从 20 起。"""
    if book in HIGH:
        return 20 + HIGH.index(book)
    return ("一二三四五六七八九".index(book[0]) + 1) * 2 + (book[3] == "下")


def place(raw):
    return min(((term(r["book"]), r["page"], r["book"]) for r in raw.get("textbook_refs") or []), default=None)


def build():
    raw = json.loads((ROOT / "data/raw/chinese-poetry/poems.json").read_text(encoding="utf-8"))
    byid, lib = {p["id"]: p for p in raw}, json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))
    poems = {}
    for p in lib["recite"] + lib["retell"]:
        if plain(p["original"]) in poems:
            continue
        if "source_id" in p:
            at = place(byid[p["source_id"]])
        else:
            at = min(filter(None, (place(r) for r in raw if r["title"] == FROM.get(p["title"]))), default=None)
        poems[plain(p["original"])] = dict(title=p["title"], lines=split(p["original"]), term=at and at[0], page=at and at[1], book=at and at[2])
    poems, senses, seen = list(poems.values()), [], set()
    for row in (ROOT / "data/senses.txt").read_text(encoding="utf-8").splitlines():
        if not row or row[0] == "#":
            continue
        char, sense, lines = row.split("|")
        uses = []
        for line in lines.split(";"):
            hit = [i for i, p in enumerate(poems) if line in p["lines"]]
            if len(hit) != 1 or char not in line or (char, line) in seen:
                raise SystemExit(f"这一行有问题：{row}\n“{line}”在 {len(hit)} 篇里找到，或者重复、不含这个字")
            seen.add((char, line))
            uses.append([hit[0], line])
        uses.sort(key=lambda u: (poems[u[0]]["term"] or 99, poems[u[0]]["page"] or 0))
        senses.append(dict(char=char, sense=sense, uses=uses))
    return dict(poems=poems, senses=senses)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    g = build()
    target = ROOT / "data/graph.json"
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(target)
    print(f"{len(g['poems'])} 篇，有课本位置的 {sum(p['term'] is not None for p in g['poems'])} 篇；{len(g['senses'])} 个字义，{sum(len(s['uses']) for s in g['senses'])} 处用例")
    print("没有课本位置：", "、".join(p["title"] for p in g["poems"] if p["term"] is None))
