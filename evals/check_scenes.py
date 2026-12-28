"""检查准备好的画面和联想问题：句子要和原文对得上，不能漏出答案。python evals/check_scenes.py"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import coach
from harness.modes import clauses
PLAIN = set("的了一不是在有上下里来去着人")  # 说话离不开的字，单独出现不算漏


def library():
    return json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["recite"]


def problems():
    known = {tuple(clauses(p["original"])) for p in library()}
    out = [f"公用问题漏出了“{c}”" for c, ask in coach.cues().items() if c in ask or len(c) != 1]
    for title, rows in coach.scenes():
        if tuple(x["line"] for x in rows) not in known:
            out.append(f"{title}：句子和原文对不上")
        for x in rows:
            c, s = x["line"], x["scene"]
            if coach.common(coach.plain(s), c) >= 2:
                out.append(f"{title}·{c}：画面里有连着两个字和原句一样")
            same = [ch for ch in dict.fromkeys(c) if ch in s and ch not in PLAIN]
            if len(same) > 2 or len(same) == 2 and len(c) <= 4:
                out.append(f"{title}·{c}：画面里和原句相同的字太多：{''.join(same)}")
            if not 8 <= len(coach.plain(s)) <= 60:
                out.append(f"{title}·{c}：画面太长或太短")
            for word, ask in x["asks"].items():
                if word not in c:
                    out.append(f"{title}·{c}：“{word}”不在这一句里")
                out += [f"{title}·{c}：{where}漏出了“{ch}”" for ch in word for where, t in (("画面", s), ("问题", ask)) if ch in t and (where == "问题" or ch not in PLAIN)]
            if len(coach.questions(x["asks"], c, [False] * len(c))) < 1:
                out.append(f"{title}·{c}：一个联想问题都没有")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    found, lib = problems(), library()
    print("\n".join(found) or "没有问题")
    left = [p["title"] for p in lib if not coach.card(clauses(p["original"]), 0)]
    print(f"{len(coach.scenes())} 首，{sum(len(r) for _, r in coach.scenes())} 句；还没写 {len(left)} 首")
