"""多人同时用：座位、排队、数据库和网页接口。不需要模型。"""
import json, random, sys, tempfile, threading, time, unittest
from http.client import HTTPConnection
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import serve
from harness import db, hub
from harness.modes import NotAllowed, Practice
from test_harness import Fake, judge

R, T = serve.LIB["recite"], serve.LIB["retell"]
POEM = next(i for i, p in enumerate(R) if p["title"] == "次北固山下")
TOWER = next(i for i, p in enumerate(T) if p["title"] == "登鹳雀楼")
INFO = dict(code="S01", grade="初中", session="第一次", consent=True)


class Resume(unittest.TestCase):
    """每走一步都存库、重新读出来，要和没中断过的一模一样。"""
    def setUp(self):
        self.db = db.DB()
        self.addCleanup(self.db.close)
        self.me = db.Student(self.db, "AAAA2222")

    def both(self, live, steps):
        for do, *a in steps:
            self.me.keep(live)
            again, _ = self.me.resume(".")
            again.client = None
            self.assertEqual(again.view(), live.view())
            getattr(again, do)(*a); getattr(live, do)(*a)
            self.assertEqual(again.view(), live.view())
            self.assertEqual({k: v for k, v in again.__dict__.items() if k not in ("client", "run")}, {k: v for k, v in live.__dict__.items() if k not in ("client", "run")})
            if live.phase == "done":
                break
        self.me.keep(live)

    def test_test_mode(self):
        p = Practice(R[POEM], "test", "recite", agent=True)
        bad = R[POEM]["original"].replace("海日生", "海日升").replace("归雁", "")
        self.both(p, [("submit", bad), ("review", bad)] + [("answer", x) for x in ("想不起来了", "不会", "给我答案") * 12])
        self.assertEqual((p.phase, self.me.resume(".")), ("done", (None, None)))  # 做完就删

    def test_assist_mode(self):
        p, say = Practice(R[POEM], "assist", "recite", agent=True), random.Random(3)
        for _ in range(150):
            if p.phase == "done":
                break
            k = p.current
            step = ("ready",) if p.stage in ("read", "learn") else ("step", say.choice([p.items[k], R[POEM]["original"], "不知道", "给点提示"])) if say.random() < .85 else ("next",)
            self.both(p, [step])
        self.assertGreater(len(p.log), 5)

    def test_retell_keeps_judgement(self):
        a = serve.App(Fake(judge(("太阳落山", "一致"), ("", "没说到"), ("", "没说到"))), store=self.me)
        a.start(dict(mode="test", task="retell", passage=TOWER))
        a.act(dict(do="submit", text="太阳落山了"))
        b = serve.App(Fake(judge(("太阳落山", "一致"), ("黄河", "一致"), ("", "没说到"))), store=self.me)
        self.assertEqual((b.practice.phase, b.practice.round1, b.practice.run.said), ("review", ("一致", "没说到", "没说到"), ["太阳落山了"]))
        b.act(dict(do="review", text="太阳落山了，黄河流进大海"))
        self.assertEqual(b.practice.selfcheck[0], "一致")

    def test_evaluation_record_continues_in_same_file(self):
        with tempfile.TemporaryDirectory() as d:
            serve.App(folder=Path(d), store=self.me).start(dict(mode="test", task="recite", passage=0, record=INFO))
            for do in ("submit", "review"):
                b = serve.App(folder=Path(d), store=self.me)
                b.act(dict(do=do, text="不会"))
            files = list(Path(d).glob("*.json"))
            self.assertEqual((len(files), json.loads(files[0].read_text(encoding="utf-8"))["reviewed"]), (1, "不会"))

    def test_broken_or_old_progress_is_dropped(self):
        self.me.keep(Practice(R[0], "test", "recite"))
        self.db.run(("UPDATE practices SET state = ?", ('{"dict": []}',)))
        self.assertEqual(self.me.resume("."), (None, None))

    def test_tidy(self):
        self.me.keep(Practice(R[0], "test", "recite"))
        self.db.tidy()
        self.assertTrue(self.me.exists())
        self.db.run(("UPDATE practices SET updated = 0", ()))
        self.db.tidy()
        self.assertFalse(self.me.exists())


class Line(unittest.TestCase):
    def test_first_come_first_served_and_never_over_limit(self):
        line, now, most, order, gate = hub.Line(2), 0, 0, [], threading.Lock()

        def work(i):
            nonlocal now, most
            with gate:
                now += 1; most = max(most, now); order.append(i)
            time.sleep(.03)
            with gate:
                now -= 1
        ts = []
        for i in range(10):
            ts.append(threading.Thread(target=line.use, args=(i, lambda i=i: work(i)))); ts[-1].start(); time.sleep(.004)
        self.assertGreater(line.ahead(9), 0)
        [t.join() for t in ts]
        self.assertEqual((most, sorted(order[:2]), line.running, line.waiting), (2, [0, 1], 0, []))
        self.assertTrue(all(abs(x - i) <= 1 for i, x in enumerate(order)), order)  # 同时放行的两个，谁先记下来不一定

    def test_failure_gives_the_slot_back(self):
        line = hub.Line(1)
        self.assertRaises(ZeroDivisionError, line.use, "a", lambda: 1 / 0)
        self.assertEqual(line.use("b", lambda: 5), 5)


class Web(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = db.DB(Path(self.tmp.name) / "t.db")
        self.addCleanup(self.data.close)
        self.open()

    def open(self):
        self.hub = hub.Hub(lambda h, code: serve.App(store=db.Student(self.data, code), hub=h, code=code, folder=Path(self.tmp.name) / "r", plan={}), 2)
        srv = serve.Server(("127.0.0.1", 0), serve.handler(self.hub))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        self.port = srv.server_port

    def ask(self, path, code=None, body=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=20)
        h = {"Cookie": "lantingqu=" + code} if code else {}
        if body is not None:
            h.update({"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json"})
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body).encode(), h)
        r = c.getresponse()
        raw, got = r.read(), (r.getheader("Set-Cookie") or "").split(";")[0].partition("=")[2]
        c.close()
        return r.status, json.loads(raw) if "json" in r.getheader("Content-Type", "") else raw, got

    def join(self):
        return self.ask("/practice")[2]

    START = dict(mode="test", task="recite")

    def test_two_students_do_not_mix(self):
        a, b = self.join(), self.join()
        self.assertNotEqual(a, b)
        self.ask("/api/start", a, dict(self.START, passage=0)); self.ask("/api/start", b, dict(self.START, passage=POEM))
        self.ask("/api/act", a, dict(do="submit", text="不会"))
        self.ask("/api/memory", a, dict(do="on"))
        x, y = self.ask("/api/state", a)[1], self.ask("/api/state", b)[1]
        self.assertEqual((x["practice"]["title"], x["practice"]["phase"], x["memory"]["on"]), (R[0]["title"], "review", True))
        self.assertEqual((y["practice"]["title"], y["practice"]["phase"], y["memory"]["on"]), ("次北固山下", "round1", False))

    def test_restart_continues(self):
        a = self.join()
        self.ask("/api/start", a, dict(self.START, passage=POEM)); self.ask("/api/act", a, dict(do="submit", text="客路青山外"))
        self.open()  # 相当于程序重启
        p = self.ask("/api/state", a)[1]["practice"]
        self.assertEqual((p["phase"], p["first"]), ("review", "客路青山外"))

    def test_change_device_and_leave(self):
        a, b = self.join(), self.join()
        self.assertEqual(self.ask("/api/enter", b, dict(code=a))[0], 409)  # 什么都没留下，找不到
        self.ask("/api/memory", a, dict(do="on"))
        s, r, got = self.ask("/api/enter", b, dict(code=f" {a[:4].lower()}-{a[4:]} "))
        self.assertEqual((s, r["code"], r["memory"]["on"], got), (200, a, True, a))
        s, r, got = self.ask("/api/leave", a, {})
        self.assertEqual((s, r["memory"]["on"], got == a, self.ask("/api/state", a)[1]["memory"]["on"]), (200, False, False, True))
        for bad in ("", "AAAA2222", "' OR 1=1", 5, None):
            self.assertEqual(self.ask("/api/enter", b, dict(code=bad))[0], 409)

    def test_code_is_not_in_database_and_browser_scripts_cannot_read_it(self):
        a = self.join()
        self.ask("/api/memory", a, dict(do="on"))
        self.assertNotIn(a, "\n".join(self.data.con.iterdump()))
        c = HTTPConnection("127.0.0.1", self.port); c.request("GET", "/practice")
        self.assertIn("HttpOnly", c.getresponse().getheader("Set-Cookie")); c.close()

    def test_only_looking_leaves_nothing(self):
        for _ in range(5):
            self.ask("/api/state", self.join())
        self.assertEqual((self.hub.seats, self.data.run(("SELECT count(*) FROM students", ()))), ({}, [(0,)]))
        self.assertEqual(self.ask("/api/start", None, dict(self.START, passage=0))[0], 409)

    def test_same_evaluation_code_on_two_devices(self):
        a, b, x = self.join(), self.join(), dict(self.START, passage=0, record=INFO)
        self.assertEqual([self.ask("/api/start", c, x)[0] for c in (a, b, a)], [200, 409, 200])

    def test_full_house_gives_seats_to_newcomers(self):
        self.hub.room = 2
        a, b, c = self.join(), self.join(), self.join()
        self.assertEqual([self.ask("/api/start", k, dict(self.START, passage=0))[0] for k in (a, b, c)], [200, 200, 409])
        self.hub.seats[a].used -= 700
        self.assertEqual(self.ask("/api/start", c, dict(self.START, passage=0))[0], 200)
        self.assertEqual(self.ask("/api/state", a)[1]["practice"]["phase"], "round1")  # 让出去的，回来还在

    def test_refusal_always_reaches_the_browser(self):
        """拒绝的时候也要先把请求收完，不然浏览器只看到断线。"""
        self.hub.room = 0
        a, big = self.join(), dict(self.START, passage=0, x="长" * 2000)
        self.assertEqual({(self.ask("/api/start", a, big)[0], self.ask("/api/start", None, big)[0]) for _ in range(30)}, {(409, 409)})

    def test_forty_at_once(self):
        codes, out = [self.join() for _ in range(40)], {}

        def go(n, code):
            p = R[n]
            r = [self.ask("/api/start", code, dict(self.START, passage=n)), self.ask("/api/act", code, dict(do="submit", text=p["original"])), self.ask("/api/act", code, dict(do="review", text=p["original"]))]
            out[n] = [x[0] for x in r], r[-1][1]["practice"]["title"], set(r[-1][1]["practice"]["round1"])
        ts = [threading.Thread(target=go, args=x) for x in enumerate(codes)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(out, {n: ([200] * 3, R[n]["title"], {"对"}) for n in range(40)})


if __name__ == "__main__":
    unittest.main()
