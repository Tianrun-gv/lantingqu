"""用真实模型走一遍复述的测试模式：检查第二轮引导是否泄题、补答后能否改判。只用 dev 复述，学生补答取自 replies。
可以传 case id；加 --plain 检查“只告知错处”的对照方式。"""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from harness import arms
from harness.engine import engine
from harness.modes import Practice

LIB = {p["title"]: p for p in json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["retell"]}
ids, style = [x for x in sys.argv[1:] if x != "--plain"], "plain" if "--plain" in sys.argv else "guided"
out = ROOT / "runs" / ("modes-" + time.strftime("%Y%m%d-%H%M%S"))
out.mkdir()
total = dict(cases=0, questions=0, told=0, keyword=0, split=0, leaks_shown=0, failures=0, locked_changed=0)
with engine(out / "engine.log") as client, (out / "rows.jsonl").open("w", encoding="utf-8") as f:
    for c in json.loads((ROOT / "evals/dev.json").read_text(encoding="utf-8")):
        if ids and c["id"] not in ids:
            continue
        t, s = time.time(), Practice(LIB[c["title"]], "test", "retell", client, style)
        s.submit(c["retell"])
        first = s.round1
        s.review(c["retell"])  # 模拟学生自查时没有改动
        while s.phase == "round2":
            k, q = s.current, s.question
            total["questions"] += 1
            total["told"] += s.telling
            total["keyword"] += "先只看“" in q
            total["split"] += "拆开看" in q
            # 引用学生原话和原文不算泄题，只查讲解之前的问题
            total["leaks_shown"] += bool(not s.telling and arms.leaked(s.run.case, k, q.replace(s._src(k), ""), s.run.said))
            r = c["replies"]
            s.answer(r.get(str(k)) or "我不记得了")
        total["cases"] += 1
        total["failures"] += s.run.use["failures"]
        total["locked_changed"] += s.round1 != first
        row = dict(id=c["id"], kind=c["kind"], gold_after=c["gold"], round1=first, revised=s.status, log=s.log, trace=s.run.trace, seconds=round(time.time() - t, 1))
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()
        print(row["id"], row["kind"], first, "→", s.status, row["seconds"], "秒")
        [print("   ", m["text"]) for m in s.log if m["who"] == "ai"]
(out / "summary.json").write_text(json.dumps(total, ensure_ascii=False), encoding="utf-8")
print(total)
