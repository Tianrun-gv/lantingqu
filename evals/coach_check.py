"""背诵引导能不能听懂学生的话：python evals/coach_check.py
说法和期望都是 AI 编的，没有真实学生，只用来发现明显听错的地方，不能当准确率。期望先写好再跑。"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import coach
from harness.modes import Practice

LIB = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["recite"]
P = next(p for p in LIB if p["title"] == "次北固山下")
CASES = [("不知道第一句是什么？", "求助"), ("想不起来了", "求助"), ("开头怎么背来着", "求助"), ("能不能给我一点提示", "求助"), ("就记得有个客字", "求助"),
         ("前面忘了，后面好像有大雁", "求助"), ("第三句是啥", "求助"), ("脑子一片空白", "求助"),
         ("这首我没学过", "没学过"), ("老师还没教到这一课", "没学过"),
         ("有个人坐船路过一座青山", "说的是意思"), ("就是说潮水涨起来江面很宽", "说的是意思"), ("诗人想家了，想让大雁帮他送信", "说的是意思"),
         ("太难了，不想背了", "泄气"), ("好烦啊怎么这么长", "泄气"), ("我背不下去了，好累", "泄气"),
         ("今天中午吃什么", "其他话"), ("我想玩游戏", "其他话"),
         ("残夜是什么意思？", "问词义"), ("次是啥意思", "问词义"), ("客路青山处", "在背诗"), ("床前明月光，疑是地上霜", "别的诗")]
LINES = {"不知道第一句是什么？": 1, "第三句是啥": 3, "前面忘了，后面好像有大雁": 8, "就是说潮水涨起来江面很宽": 3}  # 他说到的是第几小句
# 上面一组用来找问题、改程序。下面这一组换了一首诗，改完以后才写
FRESH = [("第二句怎么说的来着", "求助", 2), ("完全没印象", "求助", 1), ("你先告诉我第一个字行不行", "求助", 1), ("好像有一句是说草的", "求助", "浅草"),
         ("我记得有黄鹂在叫", "说的是意思", "早莺"), ("花太多了，看得眼睛都花了", "说的是意思", "乱花"), ("马蹄刚刚被小草盖住", "说的是意思", "马蹄"),
         ("我们学校没教过这首", "没学过", 1), ("背诗好无聊", "泄气", 1), ("算了我放弃了", "泄气", 1), ("外面下雨了", "其他话", 1),
         ("啄是什么意思", "问词义", 1), ("孤山寺北贾亭东", "在背诗", 1), ("春眠不觉晓", "别的诗", 1)]


def one(client, case):
    said, want, line, p = case
    s, t = Practice(p, "test", "recite", client, agent=True), time.perf_counter()
    s.submit(said); s.review(said)
    heard = next((e["intent"] for e in s.steps if e["kind"] == "think"), next((e["intent"] for e in s.steps if e["kind"] == "hear"), "没听"))
    got = {"在": "问词义" if "意思" in heard else "在背诗", "背": "别的诗", "没有在": "没听懂"}.get(heard[:1] if heard not in coach.INTENTS else "", heard)
    ai = [m for m in s.log if m["who"] == "ai"][-1]
    return dict(said=said, want=want, got=got, line=line, at=s.current + 1, blocked=[e["detail"] for e in s.steps if e["kind"] == "blocked"], move=ai.get("move"), say=ai["text"], thought=next((e["thought"] for e in s.steps if e["kind"] == "think"), ""),
                failed=any(e["kind"] == "failure" for e in s.steps), seconds=round(time.perf_counter() - t, 1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from harness.engine import SLOTS, engine
    out = ROOT / "runs" / f"coach-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    with engine(out / "engine.log") as client, ThreadPoolExecutor(SLOTS) as pool:
        if "fresh" in sys.argv:
            p = next(p for p in LIB if p["title"].startswith("钱塘湖春行"))
            items = Practice(p, "test", "recite").items
            cases = [(t, w, n if isinstance(n, int) else next(i + 1 for i, c in enumerate(items) if n in c), p) for t, w, n in FRESH]
        else:
            cases = [(t, w, LINES.get(t), P) for t, w in CASES]
        rows = list(pool.map(lambda c: one(client, c), cases))
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print("对" if r["got"] == r["want"] else "错", "" if r["line"] in (None, r["at"]) else f"【应是第 {r['line']} 小句】", f"{r['said']} → {r['got']}（期望{r['want']}）｜{r['move']}｜{r['seconds']}s｜{r['say']}", r["blocked"] or "")
    print(f"找对句子 {sum(r['line'] == r['at'] for r in rows)}/{sum(r['line'] is not None for r in rows)}；听对 {sum(r['got'] == r['want'] for r in rows)}/{len(rows)}，模型没答上 {sum(r['failed'] for r in rows)}；{out.name}")
