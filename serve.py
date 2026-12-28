"""练习服务：python serve.py，浏览器打开打印出的地址。只监听本机，Ctrl+C 停止。
可以很多人同时用：每个学生一个练习码、一个座位（App），数据在 data/lantingqu.db（环境变量 RT_DB 可以换地方）。
背诵比对不用模型，打开即可用；复述的判断默认用本机模型。
--no-model 只开背诵；在 .env 里填好 LLM_* 就改用那个模型；RT_LLM=local 强制用本机，RT_LLM=auto 先试接口、用不了再换本机。"""
import json, os, sys, threading, time, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("RT_GPU_WAIT", "900")  # 显卡被占着时先等一等，这期间背诵照常能用；用 CPU 判断一次复述要一两分钟
from harness import cloud, db, focus, graph, memory, report, review, voice
from harness.engine import SLOTS, engine
from harness.hub import CODE, Hub, new_code
from harness.modes import NotAllowed, Practice
from harness.records import GRADES, SESSIONS, Record

LIB = json.loads((ROOT / "data" / "library.json").read_text(encoding="utf-8"))
# 复述篇目原来没有作者和册次，选篇时要按年级找。册次和知识图谱里的课本位置一致，两篇课本里没有的算课外
ABOUT = {"登鹳雀楼": ("王之涣", "二年级上册"), "守株待兔": ("韩非子", "三年级下册"), "学而不思则罔": ("论语", "七年级上册"), "静夜思": ("李白", "一年级下册"), "刻舟求剑": ("吕氏春秋", ""), "郑人买履": ("韩非子", ""),
         "爱莲说（节选）": ("周敦颐", "七年级下册"), "悯农": ("李绅", "一年级上册"), "三人行": ("论语", "七年级上册"), "陈太丘与友期行（节选）": ("世说新语", "七年级上册"), "题西林壁": ("苏轼", "四年级上册")}
SAME = {"悯农": "悯农二首(其二)"}  # 两份名单里叫法不同的同一首，选篇时合在一起
LIB["recite"] += [dict(title=p["title"], author=ABOUT[p["title"]][0], label=ABOUT[p["title"]][1], original=p["original"]) for p in LIB["retell"] if p["title"] in ("三人行", "学而不思则罔")]  # 原文完整，也能背；节选的不行
EVAL = ROOT / "data" / "eval_passages.json"  # 老师审核过的正式篇目，只给安排好的编号用，平时练习里看不到
EVAL = json.loads(EVAL.read_text(encoding="utf-8")) if EVAL.exists() else []
PLAN = ROOT / "data" / "schedule.json"
FILES = {"/practice": ("practice.html", "text/html"), "/results": ("index.html", "text/html"), "/data.js": ("data.js", "text/javascript"), "/site.css": ("site.css", "text/css"), "/hills.webp": ("hills.webp", "image/webp"), "/seal.webp": ("seal.webp", "image/webp"), "/similarity.js": ("similarity.js", "text/javascript"), "/graph": ("graph.html", "text/html"), "/showcase": ("showcase.html", "text/html"), "/report": ("report.html", "text/html"), "/review": ("review.html", "text/html")}
AT = {t: {memory.key(p): i for i, p in enumerate(ps)} for t, ps in LIB.items()}  # 从长期记忆里的篇名找到它在列表里的位置
COOKIE = "lantingqu"
ACTIONS = {"submit": True, "review": True, "answer": True, "step": True, "hint": False, "ready": False, "prev": False, "next": False}  # 是否需要文字


class App:
    """一个学生的座位：他正在做的练习和他自己的记录。"""
    def __init__(self, client=None, model="关闭", folder=ROOT / "data" / "records", plan=None, store=None, hub=None, code=""):
        self.store, self.hub, self.code, self.used = store, hub, code, time.time()
        self.record, self.folder, self.listener = None, folder, None
        self.focus = None  # 学生自己勾选了摄像头才有
        self.memory, self.saved = memory.Memory(store), True  # 学生自己打开才记；saved：这次练习记过了
        self.plan = plan if plan is not None else json.loads(PLAN.read_text(encoding="utf-8")) if PLAN.exists() else {}
        self._client, self._model, self.practice, self.lock = client, model, None, threading.Lock()
        if store:  # 上次没做完的，接着做
            self.practice, self.record = store.resume(folder)
            self.saved = bool(self.record) or not self.practice

    @property
    def client(self):
        return self.hub.client_for(self.code) if self.hub else self._client

    @property
    def model(self):
        return self.hub.model if self.hub else self._model

    def known(self):
        return bool(self.practice) or self.memory.on

    def state(self):
        view = self.practice.view() if self.practice else None
        if view and self.focus and view["phase"] == "done":  # 做完才给看
            view["watched"] = self.focus.report()
        return dict(model=self.model, where=getattr(self.client, "where", None), voice=bool(voice.settings()), camera=bool(self.focus), practice=view, memory=dict(on=self.memory.on, due=self.due()), recording=self.record.meta["code"] if self.record else None, code=self.code)

    def due(self):
        """该复习的篇目，带上在列表里的位置。"""
        return [dict(x, passage=AT[x["task"]][x["key"]]) for x in self.memory.due() if x["key"] in AT[x["task"]]][:5]

    def report(self, sample=False):
        """学习报告。sample：编出来的示例，不碰真实记录。"""
        data = report.sample(LIB["recite"]) if sample else self.memory.data
        return dict(report.build(data, lambda x: AT.get(x["task"], {}).get(x["key"])), on=self.memory.on, sample=sample)

    def remember(self, b):
        """打开、关闭或清空长期记忆。"""
        do = b["do"]
        if do not in ("on", "off", "clear"):
            raise ValueError
        self.memory.clear() if do == "clear" else self.memory.switch(do == "on")

    def start(self, b):
        info = b.get("record")
        code = str(info["code"]).strip().upper() if info else ""
        if code and self.hub:
            with self.hub.booking:
                if any(s is not self and s.record and s.record.meta["code"] == code and s.practice.phase != "done" and time.time() - s.used < 600 for s in list(self.hub.seats.values())):
                    raise NotAllowed("这个编号正在另一台设备上用。请先在那边做完，或者过十分钟再试")
                self._start(b, info, code)
        else:
            self._start(b, info, code)
        self.keep()

    def keep(self):
        if self.store:
            self.store.keep(self.practice, self.record)

    def _start(self, b, info, code):
        if code in self.plan:
            return self.start_planned(info, code)
        task, i = b["task"], int(b["passage"])
        if task == "retell" and not self.client:
            raise NotAllowed("复述还没有准备好，请稍等再试")
        if not 0 <= i < len(LIB[task]):
            raise ValueError
        term = int(b["term"]) if b.get("term") else None  # 学生学到哪一册，不填就按这一篇的位置算
        if term is not None and term not in graph.TERMS:
            raise ValueError
        practice = Practice(LIB[task][i], b["mode"], task, self.client, agent=os.environ.get("RT_GUIDE", "agent") == "agent" and (not info or b["mode"] == "assist"), term=term, past=None if info or b["mode"] == "test" else self.memory.past(LIB[task][i], task))  # 评测记录的测试模式保持固定引导，和评测方案一致
        record = Record(info, practice, self.folder) if info else None
        self.practice, self.record, self.saved = practice, record, bool(info)  # 参加评测的不进长期记忆
        self.focus = focus.Focus(quiet=b["mode"] == "test") if b.get("camera") is True and not info else None  # 参加评测时不开，免得影响表现

    def start_planned(self, info, code):
        """编号有安排时，篇目、方式和顺序都按安排来，不由现场的人选，也不在页面上说明分组。"""
        if not self.client:
            raise NotAllowed("复述还没有准备好，请稍等再试")
        done = {}
        for p in self.folder.glob("*.json"):
            r = json.loads(p.read_text(encoding="utf-8"))
            if r["code"] == code and r.get("scheduled"):
                done.setdefault(r["session"], {})[r["title"]] = r["started"][:10]
        first, now = done.get("第一次", {}), done.get(info["session"], {})
        left = [x for x in self.plan[code] if x["title"] not in now]  # 交过卷的不能重做
        if info["session"] == "隔天复测":
            if len(first) < len(self.plan[code]):
                raise NotAllowed("第一次还没有做完，不能开始隔天复测")
            if max(first.values()) >= time.strftime("%Y-%m-%d"):
                raise NotAllowed("第一次是今天做的，请明天再来复测")
        if not left:
            raise NotAllowed("这个编号在这一场的篇目都做完了")
        passage = next(p for p in EVAL + LIB["retell"] if p["title"] == left[0]["title"])
        practice = Practice(passage, "test", "retell", self.client, left[0]["style"])
        self.record, self.practice, self.focus = Record(info, practice, self.folder, scheduled=True), practice, None

    def act(self, b):
        do = b["do"]
        text = str(b.get("text", "")).strip()[:500]
        if not self.practice or (ACTIONS[do] and not text):
            raise ValueError
        p, raw = self.practice, text
        p.client = p.client or self.client  # 背诵可以在模型准备好之前开始
        if p.run and not p.run.client:  # 从数据库接回来的
            p.run.client = p.client
        if p.task == "retell" and not p.client:
            raise NotAllowed("复述还没有准备好，请稍等再试")
        if self.crowded() and (p.task == "retell" or do in ("answer", "step", "hint")):
            raise NotAllowed("现在用的人太多了，请过一会儿再交")
        if ACTIONS[do] and b.get("voice") is True and p.task == "recite":  # 语音分不出同音字，按读音比对
            text = voice.same_sound(p.p["original"], text)
        getattr(p, do)(*([text] if ACTIONS[do] else []))
        if self.record and b.get("voice") is True:
            self.record.voice.append(dict(do=do, text=raw))
        if self.record:
            self.record.save()
        if p.phase == "done" and not self.saved:
            self.memory.add(p)
            self.saved = True
        self.keep()

    def crowded(self):
        return bool(self.hub and self.hub.line.full())

    def watch(self, jpeg, active):
        """收一张摄像头画面，看完就丢。测试模式不透露任何情况。"""
        f, p = self.focus, self.practice
        if not f or not p or p.phase == "done":
            raise NotAllowed("现在不需要摄像头")
        place = f"第 {p.current + 1} 句" if p.mode == "assist" else dict(round1="独立完成", review="自己检查", round2="逐处修订")[p.phase]
        return dict(nudge=f.frame(jpeg, place, active))

    def review(self, b):
        """老师复核：粘贴一段复述，返回逐点判断。不影响学生正在做的练习。"""
        if not self.client:
            raise NotAllowed("还没有准备好，请稍等再试")
        if self.crowded():
            raise NotAllowed("现在用的人太多了，请过一会儿再试")
        text = str(b["text"]).strip()
        if not 1 <= len(text) <= review.LIMITS["said"]:
            raise ValueError
        i = b.get("passage")
        if i is not None and not 0 <= int(i) < len(LIB["retell"]):
            raise ValueError
        return review.check(self.client, review.custom(b) if i is None else LIB["retell"][int(i)], text)

    def listen(self, do, sid, pcm):
        """语音输入的三步：start 开始，chunk 送一小段声音，end 结束并等最终文字。只处理当前这一段录音。"""
        if do == "start":
            conf = voice.settings()
            if not conf:
                raise NotAllowed("现在还不能用语音，请先打字")
            if self.listener:
                self.listener.close()
            self.listener = voice.Listener(conf)
        x = self.listener
        if not x or do != "start" and sid != x.id:
            raise NotAllowed("这段录音已经结束，请重新开始")
        if do == "chunk":
            x.feed(pcm)
        if do == "end":
            x.finish()
        return dict(id=x.id, text=x.text, error=x.error)


def handler(hub):
    class H(BaseHTTPRequestHandler):
        timeout, fresh = 60, None  # 对方一直不把话说完，就不等了

        def who(self):
            """这个浏览器的练习码；没有就发一个新的。"""
            for x in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = x.strip().partition("=")
                if k == COOKIE and CODE.fullmatch(v):
                    return v
            self.fresh = new_code()
            return self.fresh

        def log_message(self, *a):
            pass

        def send(self, body, kind="application/json", code=200):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if self.fresh:
                self.send_header("Set-Cookie", f"{COOKIE}={self.fresh}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":  # 打开网站先看作品介绍
                self.send_response(302)
                self.send_header("Location", "/showcase")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            if self.path in FILES:
                name, kind = FILES[self.path]
                if kind == "text/html":
                    self.who()
                return self.send((ROOT / "web" / name).read_bytes(), kind)
            if self.path == "/api/library":  # 只给篇名，不给原文，免得测试前就能看到
                return self.send(dict(grades=GRADES, sessions=SESSIONS, terms=graph.TERMS, **{t: [dict(title=SAME.get(p["title"], p["title"]), author=p.get("author") or ABOUT.get(p["title"], ("", ""))[0], label=p.get("label") or ABOUT.get(p["title"], ("", ""))[1]) for p in ps] for t, ps in LIB.items()}))
            if self.path == "/api/graph":
                return self.send(graph.load())
            code = self.who()
            if self.path == "/api/queue":
                return self.send(dict(ahead=hub.line.ahead(code)))
            app = hub.seat(code)
            if self.path == "/api/review/last":
                r = review.last(app.practice)
                return self.send(r) if r else self.send(dict(error="还没有做完的复述练习。做完一次再来，或者粘贴一段文字"), code=409)
            if self.path in ("/api/report", "/api/report/sample"):
                return self.send(app.report(self.path.endswith("sample")))
            if self.path == "/api/state":
                return self.send(app.state())
            self.send(dict(error="没有这个页面"), code=404)

        def voice(self, app, do):
            try:
                n = int(self.headers.get("Content-Length", 0))
                if do not in ("start", "chunk", "end") or not 0 <= n <= 65536 or n % 2:
                    raise ValueError
                self.send(app.listen(do, self.headers.get("X-Voice"), self.body))
            except NotAllowed as exc:
                self.send(dict(error=str(exc)), code=409)
            except ValueError:
                self.send(dict(error="请求无效"), code=400)

        def camera(self, app):
            """画面不排队等评分：模型在想的时候也照常看。"""
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 300000:
                    raise ValueError
                self.send(app.watch(self.body, self.headers.get("X-Active") == "1"))
            except NotAllowed as exc:
                self.send(dict(error=str(exc)), code=409)
            except ValueError:
                self.send(dict(error="请求无效"), code=400)
            except Exception as exc:
                self.send(dict(error="看不了画面：" + type(exc).__name__), code=500)

        def do_POST(self):
            sound, cam = self.path.startswith("/api/voice/"), self.path == "/api/focus"
            try:  # 先收完再说行不行。没收完就回话，浏览器只会看到断线，看不到原因
                self.body = self.rfile.read(min(max(int(self.headers.get("Content-Length", 0)), 0), 300000))
            except ValueError:
                self.body = b""
            if self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}" or self.headers.get("Content-Type") != ("application/octet-stream" if sound else "image/jpeg" if cam else "application/json"):
                return self.send(dict(error="拒绝"), code=403)
            code = self.who()
            if self.fresh:  # 每个页面打开时都会发练习码，没有就是浏览器不让存
                return self.send(dict(error="没有认出这台设备，请刷新页面再试；还不行，就看看浏览器是不是禁用了 Cookie"), code=409)
            if self.path in ("/api/enter", "/api/leave"):
                return self.switch(code)
            try:
                app = hub.seat(code, sit=True)
            except NotAllowed as exc:
                return self.send(dict(error=str(exc)), code=409)
            if cam:
                return self.camera(app)
            if sound:
                return self.voice(app, self.path[len("/api/voice/"):])
            if not app.lock.acquire(blocking=False):
                return self.send(dict(error="上一步还没处理完，请稍等"), code=409)
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n < 8192:
                    raise ValueError
                b = json.loads(self.body)
                out = {"/api/start": app.start, "/api/act": app.act, "/api/review": app.review, "/api/memory": app.remember}[self.path](b)
                self.send(out or app.state())
            except NotAllowed as exc:
                self.send(dict(error=str(exc)), code=409)
            except (KeyError, ValueError, TypeError):
                self.send(dict(error="请求无效"), code=400)
            except Exception:
                traceback.print_exc()  # 细节留在后台，不给学生看
                self.send(dict(error="刚才出了点问题，请再试一次"), code=500)
            finally:
                app.lock.release()

        def switch(self, code):
            """换人：enter 用已有的练习码进来，leave 换一个新的练习码。原来那位的记录都还在。"""
            try:
                n = int(self.headers["Content-Length"])
                b = json.loads(self.body) if 0 < n < 200 else {}
                self.fresh = hub.find(b["code"]) if self.path == "/api/enter" else new_code()
                self.send(hub.seat(self.fresh).state())
            except NotAllowed as exc:
                self.send(dict(error=str(exc)), code=409)
            except (KeyError, ValueError, TypeError):
                self.send(dict(error="请求无效"), code=400)
    return H


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # 默认只有 5，一个班同时点就会有人连不上


def run_model(hub, stop):
    choice = os.environ.get("RT_LLM") or ("cloud" if cloud.settings() else "local")
    if choice != "local":
        client, why = cloud.ready()
        if client:
            print("复述判断使用：" + client.model, flush=True)
            hub.client, hub.model = client, "就绪"
            return
        print("接口用不了：" + why, flush=True)
        if choice == "cloud":
            hub.model = "接口用不了：" + why
            return
    try:
        with engine(ROOT / "runs" / "serve-engine.log") as client:
            hub.client, hub.model = client, "就绪"
            stop.wait()
    except Exception as exc:
        print("模型没有启动，背诵照常可用：", exc, flush=True)
        hub.model = "启动失败：" + type(exc).__name__
    finally:
        hub.client = None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    (ROOT / "runs").mkdir(exist_ok=True)
    data, stop, worker = db.DB(os.environ.get("RT_DB") or db.FILE), threading.Event(), None
    def tidy():
        while True:
            data.tidy()
            if stop.wait(3600):
                return
    cleaner = threading.Thread(target=tidy)
    cleaner.start()
    hub = Hub(lambda h, code: App(store=db.Student(data, code), hub=h, code=code), SLOTS)
    srv = Server(("127.0.0.1", int(os.environ.get("PORT", 8770))), handler(hub))
    if "--no-model" not in sys.argv:
        hub.model = "加载中"
        worker = threading.Thread(target=run_model, args=(hub, stop))
        worker.start()
    url = f"http://127.0.0.1:{srv.server_port}/"
    print("打开", url, "，Ctrl+C 停止", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        cleaner.join()
        if worker:
            worker.join()
        data.close()
