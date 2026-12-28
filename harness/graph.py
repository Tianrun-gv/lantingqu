"""诗词知识图谱：学生学到哪里了，之前哪一句用过同一个字、同一个意思。数据由 evals/build_graph.py 生成。

- “学过”只看课本顺序：比现在这一篇更早出现的。学生可以自己说学到哪一册。位置不明时不引用，教材顺序不能证明学生学过。
- 字义没有标的，不猜。"""
import functools, json
from pathlib import Path
from .feedback import plain, split

FILE = Path(__file__).resolve().parent.parent / "data" / "graph.json"
TERMS = {t: "一二三四五六七八九"[t // 2 - 1] + "年级" + "上下"[t % 2] + "册" for t in range(2, 20)} | {20: "高中"}


def load():
    return _read_graph(FILE.stat().st_mtime_ns)


@functools.lru_cache(1)
def _read_graph(modified_ns):
    return json.loads(FILE.read_text(encoding="utf-8"))


def limit(original, term=None):
    """学到了哪里：(册, 页)，只引用在它之前的例句。和这一篇同一册时看页码；不同册时，学生正在学的那一册不算，只算更早的。"""
    here = next(((p["term"], p["page"]) for p in load()["poems"] if "".join(p["lines"]) == plain(original) and p["term"]), None)
    return here if term is None or here and here[0] == term else (term, 0)


def learned(char, src, original, until):
    """src 里的 char 是什么意思；较早的篇目里，哪些句子的这个字也是这个意思。教材位置最近的在前。"""
    if not until:
        return []
    g, own = load(), plain(original)
    for s in g["senses"]:
        if s["char"] == char and any(line in split(src) and "".join(g["poems"][i]["lines"]) == own for i, line in s["uses"]):
            before = [(p, line) for p, line in ((g["poems"][i], line) for i, line in s["uses"])
                      if p["term"] and (p["term"], p["page"]) < tuple(until) and "".join(p["lines"]) != own]
            return [dict(诗句=line, 篇名=p["title"], 学于=p["book"], 意思=s["sense"]) for p, line in reversed(before)][:3]
    return []
