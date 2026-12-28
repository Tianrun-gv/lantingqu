"""压力测试：模拟很多学生同时用。python evals/load.py，用本机模型和临时数据库，不碰真实数据。
学生的话是编的，只看等多久、有没有出错、有没有拿到别人的结果，不看判得准不准。"""
import json, os, random, statistics, subprocess, sys, tempfile, threading, time
from http.client import HTTPConnection
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("PORT", 8776))
SAY = {"登鹳雀楼": "太阳靠着山落下去了，黄河往大海流。想看得更远，就要再上一层楼。", "静夜思": "床前有明亮的月光，好像地上结了霜。抬头看月亮，低下头想念家乡。", "悯农": "中午还在锄草，汗水滴到土里。谁知道盘子里的饭，每一粒都很辛苦。", "题西林壁": "横着看是岭，侧着看是峰，远近高低样子都不一样。认不清庐山，是因为自己就在山里。"}


def models():
    """正在运行的模型进程数。别的程序同时用显卡时会慢十倍，测出来的不算数。"""
    return subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe"], capture_output=True, text=True, errors="replace").stdout.count("llama-server.exe")


class Student:
    def __init__(self):
        self.code = None
        self.ask("/practice")

    def ask(self, path, body=None):
        c = HTTPConnection("127.0.0.1", PORT, timeout=170)
        h = {"Cookie": "lantingqu=" + self.code} if self.code else {}
        if body is not None:
            h.update({"Origin": f"http://127.0.0.1:{PORT}", "Content-Type": "application/json"})
        t = time.perf_counter()
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body).encode(), h)
        r = c.getresponse()
        data, new = r.read(), r.getheader("Set-Cookie")
        c.close()
        if new:
            self.code = new.split("=")[1].split(";")[0]
        return r.status, data, time.perf_counter() - t


def together(jobs):
    ts = [threading.Thread(target=j) for j in jobs]
    [t.start() for t in ts]; [t.join() for t in ts]


def line(name, took, bad):
    took = sorted(took)
    print(f"{name}：一半人在 {statistics.median(took):.1f} 秒内拿到，最久 {took[-1]:.1f} 秒，出错 {bad}", flush=True)
    return dict(name=name, n=len(took), median=round(statistics.median(took), 2), slowest=round(took[-1], 2), bad=bad)


def burst(lib, n, task):
    """n 个人同一刻交卷：最坏的情况。"""
    took, bad, gate, ps = [], [], threading.Barrier(n), lib[task]
    names = list(SAY) if task == "retell" else [p["title"] for p in ps]

    def go(i):
        s, title = Student(), names[i % len(names)]
        k = next(j for j, p in enumerate(ps) if p["title"] in (title, {"悯农": "悯农二首(其二)"}.get(title)))
        a = s.ask("/api/start", dict(mode="test", task=task, passage=k))
        gate.wait()
        try:
            code, data, t = s.ask("/api/act", dict(do="submit", text=SAY.get(title, "不会")))
        except OSError as exc:
            return bad.append((title, type(exc).__name__))
        p = json.loads(data).get("practice") or {}
        took.append(t)
        if (a[0], code, p.get("title"), p.get("first")) != (200, 200, title, SAY.get(title, "不会")):
            bad.append((title, code, data[:120].decode(errors="replace")))
    together([lambda i=i: go(i) for i in range(n)])
    print("  ", bad[:3]) if bad else None
    return line(f"{n} 人同时交{'复述' if task == 'retell' else '背诵'}", took, len(bad))


def lesson(lib, n, seconds):
    """n 个人各练各的，每次想 15 到 45 秒再说：更像一节课。"""
    took, bad, stop = [], [], time.time() + seconds

    def go(i):
        r, s, title = random.Random(i), Student(), list(SAY)[i % 4]
        k = next(j for j, p in enumerate(lib["retell"]) if p["title"] in (title, {"悯农": "悯农二首(其二)"}.get(title)))
        s.ask("/api/start", dict(mode="assist", task="retell", passage=k))
        time.sleep(r.uniform(0, 30))
        while time.time() < stop:
            try:
                code, data, t = s.ask("/api/act", r.choice([dict(do="hint"), dict(do="step", text=r.choice(SAY[title].rstrip("。").split("，")))]))
            except OSError as exc:
                bad.append(type(exc).__name__)
                continue
            took.append(t)
            v = json.loads(data).get("practice") or {}
            if code != 200 or v.get("title") != title:
                bad.append((code, data[:120].decode(errors="replace")))
            if v.get("phase") == "done":
                s.ask("/api/start", dict(mode="assist", task="retell", passage=k))
            time.sleep(r.uniform(15, 45))
    together([lambda i=i: go(i) for i in range(n)])
    return line(f"{n} 人各练各的复述，{seconds} 秒里提问 {len(took)} 次", took, len(bad)) | dict(bad_detail=bad[:3])


if __name__ == "__main__":
    # recite：不用模型；burst：同时交复述；lesson：像一节课那样练复述
    kind = sys.argv[1]
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        srv = subprocess.Popen([sys.executable, "-B", "serve.py", "--no-browser"] + ["--no-model"] * (kind == "recite"), cwd=ROOT, env=dict(os.environ, PORT=str(PORT), RT_DB=str(Path(d) / "t.db")))
        try:
            for _ in range(120):
                time.sleep(.5)
                try:
                    if json.loads(Student().ask("/api/state")[1])["model"] == ("关闭" if kind == "recite" else "就绪"):
                        break
                except OSError:
                    pass
            else:
                sys.exit("没有准备好")
            lib = json.loads(Student().ask("/api/library")[1])
            if kind == "recite":
                rows = [burst(lib, n, "recite") for n in (1, 30, 100, 190)]
            elif kind == "burst":
                burst(lib, 1, "retell")  # 热身，不算
                rows = [burst(lib, n, "retell") | dict(alone=models() == 1) for n in map(int, sys.argv[2:] or (1, 4, 8, 16, 30))]
            else:
                rows = [lesson(lib, n, 75) | dict(alone=models() == 1) for n in map(int, sys.argv[2:] or (30,))]
            print("显卡一直只有它在用：", all(x.get("alone", True) for x in rows), flush=True)
            (ROOT / "runs" / f"load-{'-'.join(sys.argv[1:])}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        finally:  # 连同它启动的模型一起停，只停自己启动的这一个
            subprocess.run(["taskkill", "/PID", str(srv.pid), "/T", "/F"], capture_output=True)
