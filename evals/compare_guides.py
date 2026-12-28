"""固定引导和 agent 引导的对比。用同一批自编的错误回答，看两种方式各说了什么。
只能检查：有没有泄露答案、有没有重复、有没有指着具体的词、用了几种方法、要等多久。
学生会不会因此学会，这里测不出来，需要老师看，更需要真实学生试。

python evals/compare_guides.py [dev|test] [agent]    加 agent 只跑 agent，不生成盲评页。dev 用来调试，test 只用来最后对比。结果存到 runs/guides-时间/"""
import json, random, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import arms, graph
from harness.engine import SLOTS, engine
from harness.modes import Practice

LIB = {p["title"]: p for p in json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))["retell"]}
PART = sys.argv[1] if len(sys.argv) > 1 else "dev"
CASES = json.loads((ROOT / "evals/guide_cases.json").read_text(encoding="utf-8"))[PART]

WAYS = (True,) if "agent" in sys.argv[2:] else (False, True)


def run(client, case, agent):
    title, k, replies = case
    s, turns = Practice(LIB[title], "assist", "retell", client, agent=agent), []
    s.current = k
    for text in replies:
        n, start = len(s.steps), time.perf_counter()
        s.step(text)
        if s._good(s.status[k]):
            turns.append(dict(student=text, passed=True))
            break
        m = s.log[-1]
        turns.append(dict(student=text, teacher=m["text"], move=m.get("move"), seconds=round(time.perf_counter() - start, 1), steps=s.steps[n:]))
    return dict(title=title, k=k, src=s._src(k), ref=s.items[k], way="agent" if agent else "固定", turns=turns)


def cited(rows):
    """引用的诗里，有几句是照课本顺序还没学到的（按这一篇所在的位置算）。"""
    at, out = {p["title"]: (p["term"] or 99, p["page"] or 0) for p in graph.load()["poems"]}, []
    for r in rows:
        until = graph.limit(LIB[r["title"]]["original"])
        for x in r["turns"]:
            if x.get("move") == "学过的诗":
                name = re.search("《(.+?)》", x["teacher"])[1]
                out.append((r["title"], name, bool(until) and at[name] < tuple(until)))
    return out


def score(rows):
    out = {}
    for way in sorted({r["way"] for r in rows}, reverse=True):
        t = [(r, i, x) for r in rows if r["way"] == way for i, x in enumerate(r["turns"]) if "teacher" in x]
        tell = lambda x: "意思是：" in x["teacher"]
        ask = [(r, i, x) for r, i, x in t if not tell(x)]
        # 原文里有的词、学生说过的词、转述学生误解的那半句，都不算泄露；“二选一”本来就含答案，单独计数
        bare = lambda x: re.sub(r"理解成了“[^”]*”", "", x["teacher"])
        leak = [x["teacher"] for r, i, x in ask if "还是“" not in x["teacher"] and "，还是" not in x["teacher"]
                and any(w not in arms._plain(LIB[r["title"]]["original"]) for w in arms.leaked(LIB[r["title"]], r["k"], bare(x), [y["student"] for y in r["turns"][:i + 1]]))]
        steps = [e for _, _, x in t for e in x["steps"]]
        out[way] = dict(引导次数=len(ask), 二选一=sum("，还是" in x["teacher"] for _, _, x in ask), 泄露答案=len(leak), 泄露的话=leak, 平均秒=round(sum(x["seconds"] for _, _, x in t) / max(1, len(t)), 1), 最长秒=max(x["seconds"] for _, _, x in t),
                        讲解=len(t) - len(ask), 方法={m: sum(x["move"] == m for _, _, x in t) for m in {x["move"] for _, _, x in t} if m},
                        引用学过=sum(ok for *_, ok in cited([r for r in rows if r["way"] == way])), 引用没学过=sum(not ok for *_, ok in cited([r for r in rows if r["way"] == way])),
                        查诗=sum(e["kind"] == "tool" for e in steps), 被拦下=sum(e["kind"] == "blocked" for e in steps), 退回固定=sum(x["move"] == "固定引导" for _, _, x in t))
    return out


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>引导方式盲评</title>
<style>body{font:17px/1.7 "Microsoft YaHei",sans-serif;max-width:960px;margin:0 auto;padding:28px 20px;background:#edf3f1;color:#12262e}.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}.card{background:#fff;border:1px solid #c9d8d3;border-radius:10px;padding:14px 18px}.s{color:#52666a}.p{margin:0 0 10px}button{font:inherit;padding:9px 18px;border:1px solid #8fb0a7;border-radius:8px;background:#fff;cursor:pointer;margin:14px 8px 0 0}button.on{background:#217a68;color:#fff}@media(max-width:640px){.pair{grid-template-columns:1fr}}</style>
<h1 id="h"></h1><p id="q"></p><div class="pair"><div class="card" id="a"></div><div class="card" id="b"></div></div><div id="acts"></div><p id="n" class="s"></p>
<script>const D=__DATA__,KEY='__KEY__',$=i=>document.getElementById(i),E=(t,x,c)=>{const e=document.createElement(t);e.textContent=x;e.className=c||'';return e};
let V=JSON.parse(localStorage.getItem(KEY)||'{}'),i=Math.max(0,D.findIndex((_,k)=>!V[k]));if(Object.keys(V).length===D.length)i=D.length;
function draw(){const O=['A 更好','B 更好','差不多','都不好'];document.title='引导方式盲评 '+D.map((_,k)=>V[k]?'AB=X'[O.indexOf(V[k])]:'-').join('');if(i>=D.length){const c={};D.forEach((d,k)=>{const v=V[k],w=v==='A 更好'?d.ways[0]:v==='B 更好'?d.ways[1]:v;c[w]=(c[w]||0)+1});$('h').textContent='评完了';$('q').textContent=`agent 更好 ${c.agent||0}，固定引导更好 ${c['固定']||0}，差不多 ${c['差不多']||0}，都不好 ${c['都不好']||0}`;$('a').hidden=$('b').hidden=true;$('n').textContent='把这一行告诉我就行。';$('acts').replaceChildren();const b=E('button','返回检查');b.onclick=()=>{i=D.length-1;draw()};$('acts').append(b);return}
const d=D[i];$('a').hidden=$('b').hidden=false;$('h').textContent=`第 ${i+1} 组，共 ${D.length} 组：${d.src}`;$('q').textContent='参考意思：'+d.ref+'。哪一边更能帮学生自己想明白？';
['a','b'].forEach((n,j)=>{$(n).replaceChildren(E('b',j?'B':'A'),...d.talk[j].flatMap(t=>[E('p','学生：'+t[0],'p s'),E('p','老师：'+t[1],'p')]))});
$('acts').replaceChildren(...O.map(o=>{const b=E('button',o,V[i]===o?'on':'');b.onclick=()=>{V[i]=o;localStorage.setItem(KEY,JSON.stringify(V));i++;draw()};return b}));if(i){const b=E('button','上一组');b.onclick=()=>{i--;draw()};$('acts').append(b)}$('n').textContent='这里不标哪边是哪种方式，评完才显示结果。选择只保存在这个浏览器里。'}draw()</script></html>"""


def blind(rows):
    """盲评页：两种引导并排，左右随机，不标来源。只放前两轮，讲解两边一样，不用比。"""
    rng, data = random.Random(7), []
    for case in CASES:
        pair = [next(r for r in rows if r["way"] == w and r["title"] == case[0] and r["k"] == case[1]) for w in ("固定", "agent")]
        rng.shuffle(pair)
        data.append(dict(src=pair[0]["src"], ref=pair[0]["ref"], ways=[r["way"] for r in pair],
                         talk=[[[x["student"], x.get("teacher", "（通过）")] for x in r["turns"][:2]] for r in pair]))
    path = ROOT / "data" / "ratings" / time.strftime("引导盲评-%Y%m%d-%H%M%S.html")
    path.parent.mkdir(exist_ok=True)
    path.write_text(PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")).replace("__KEY__", path.stem), encoding="utf-8")
    return path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out = ROOT / "runs" / time.strftime(f"guides-{PART}-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    with engine(out / "engine.log") as client, ThreadPoolExecutor(SLOTS) as pool:
        rows = list(pool.map(lambda j: run(client, *j), [(c, a) for c in CASES for a in WAYS]))
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(score(rows), ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        if r["way"] == "agent":
            print(f"\n== {r['title']}｜{r['src']}")
            for x in r["turns"]:
                print("  生：", x["student"])
                for e in x.get("steps", []):
                    if e["kind"] != "see":
                        print("     ·", {n: v for n, v in e.items() if n != "item"})
                print("  师：", x.get("teacher", "（通过）"), x.get("move", ""), x.get("seconds", ""))
    if PART == "test" and len(WAYS) == 2:
        print("盲评页：", blind(rows))
    print(json.dumps(score(rows), ensure_ascii=False, indent=1))
    print(out)
