"""背诵反馈。每条都交代三件事：哪些对了，错在哪里、是什么错，下一步怎么改。先不给答案，仍不会再给更具体的线索。

错误由代码比对得出，不经过大模型：逐字核对要准，也不能编。依据见 docs/教学设计.md。"""
import difflib, functools, json, re
from pathlib import Path
from .voice import sound

LIBRARY = Path(__file__).resolve().parent.parent / "data" / "library.json"
plain = lambda t: re.sub(r"[^\w]", "", t)
split = lambda t: [c for c in re.split(r"[，。；：！？、\s]+", re.sub(r"[“”‘’《》]", "", t)) if c]


@functools.lru_cache(1)
def poems():
    out = {}
    for ps in json.loads(LIBRARY.read_text(encoding="utf-8")).values():
        for p in ps:
            out.setdefault(plain(p["original"]), dict(title=p["title"], author=p.get("author") or "", items=split(p["original"]), grade=p.get("grade")))
    return list(out.values())


def other_poem(original, said):
    """学生背的主要是另一首时，返回那一首。"""
    own, said = set(split(original)), plain(said)
    best = max(((sum(len(c) for c in p["items"] if len(c) > 2 and c not in own and c in said), p) for p in poems() if plain(original) != "".join(p["items"])),
               key=lambda x: x[0], default=(0, None))
    return best[1] if best[0] >= 8 and best[0] * 2 >= len(said) else None


def source_of(piece, own):
    """这一小句如果出自别的诗，返回那首诗。"""
    return None if len(piece) < 4 or piece in own else next((p for p in poems() if piece in p["items"]), None)


def name(p):
    return f"《{p['title']}》" + (f"（{p['author']}）" if p["author"] else "")


def which(ks):
    """第 1、2 句"""
    return "第 " + "、".join(str(k + 1) for k in ks) + " 小句"


def overview(items, good):
    right = [k for k, g in enumerate(good) if g]
    wrong = [k for k, g in enumerate(good) if not g]
    return f"一共 {len(items)} 小句，你背对了 {len(right)} 句。" + (f"要改的是{which(wrong)}。" if len(wrong) > 1 else "") if len(items) > 1 and right else ""


def start_over(passage, items, said):
    """整首都没对上时，先说清是背成了别的诗，还是没想起来，再请他整首重来。"""
    other, title = other_poem(passage["original"], said), name(dict(passage, author=passage.get("author") or ""))
    what = (f"你背的是{name(other)}，这次要背的是{title}。不是错了几个字，是整首背成了另一首。" if other
            else f"你背的内容和{title}对不上，是整首没想起来，不是错了几个字。")
    size = len(items[0])
    same = f"，每小句 {size} 个字" if all(len(x) == size for x in items) else ""
    return what + f"怎么改：{'先不管刚才那首，' if other else ''}想想题目“{passage['title']}”在说什么。这一首共 {len(items)} 小句{same}，第一句的第一个字是“{items[0][0]}”。试着从头背一遍，想起几句背几句。"


def clause(items, k, said, tries, whole=""):
    """一小句的反馈。said 是学生背的这一小句，whole 是他背的全文；tries 是这一处已经改过几次。"""
    c, before = items[k], f"“{items[k - 1]}”的下一句" if k else "全文的第一句"
    head = f"第 {k + 1} 小句（{before}）"
    if c in plain(whole) and not tries and (c not in said or any(x in said for x in items if x != c)):
        return f"{head}你会背，只是顺序放错了。怎么改：" + (f"从“{items[k - 1]}”开始接着往下背。" if k else "想想哪一句该在最前面，从头按顺序再背一遍。")
    if not said:
        if not tries:
            return f"{head}漏了。怎么改：" + (f"把“{items[k - 1]}”再念一遍，顺着往下接。" if k else "先想想题目说的是什么，再从头起一句。")
        return f"{head}还没想起来。给你一点线索：这一句有 {len(c)} 个字，第一个字是“{c[0]}”。"
    if said in items:
        return f"{head}背成了第 {items.index(said) + 1} 小句“{said}”。" + (f"怎么改：想想{before}应该接什么。" if not tries else f"线索：这一句的第一个字是“{c[0]}”。")
    src = source_of(said, items)
    if src:
        return f"{head}串到别的诗了：“{said}”是{name(src)}里的。" + (f"怎么改：回到这一首，想想{before}是什么。" if not tries else f"线索：这一句的第一个字是“{c[0]}”。")
    ops = [o for o in difflib.SequenceMatcher(None, c, said, autojunk=False).get_opcodes() if o[0] != "equal"]
    if len(c) == len(said):  # 字数一样，按位置比，说得更清楚
        ops = [("replace", i, i + 1, i, i + 1) for i in range(len(c)) if c[i] != said[i]]
    off = sum(max(b - a, e - d) for _, a, b, d, e in ops)
    if off * 2 > len(c):
        return f"{head}整句没对上：你背的是“{said[:20]}”。" + (f"怎么改：不用一个字一个字改，重新想想{before}是什么。" if not tries else f"线索：这一句有 {len(c)} 个字，第一个字是“{c[0]}”。")
    says, cues = [], []
    for kind, a, b, d, e in ops:
        if kind == "insert":
            says.append(f"多了“{said[d:e]}”")
            cues.append("把多出来的字去掉")
        elif kind == "delete":
            says.append((f"“{c[:a]}”后面" if a else "开头") + f"少了 {b - a} 个字")
            cues.append("少的字读“" + " ".join(sound(x) for x in c[a:b]) + "”")
        else:
            says.append((f"第 {a + 1} 个字" if b - a == 1 else f"第 {a + 1} 到 {b} 个字") + f"“{said[d:e]}”错了")
            cues.append("正确的字读“" + " ".join(sound(x) for x in c[a:b]) + "”")
    fix = "怎么改：其他字都对，只改这里，再把整句背一遍。" if not tries else "线索：" + "，".join(cues) + "。"
    return f"{head}你背的是“{said}”，" + "，".join(says) + "。" + fix
