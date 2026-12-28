"""语音输入。麦克风的 16 kHz、单声道、16 位 PCM 边录边传给豆包流式识别。

密钥从环境变量或 .env 读取，不写进代码。声音会离开本机，本项目不保存录音。
语音分不出同音字，所以语音背诵按读音比对，见 same_sound。"""
import ctypes, difflib, functools, gzip, json, os, queue, re, struct, threading, uuid

FIELDS = dict(url="ASR_URL", app="ASR_APP_ID", key="ASR_ACCESS_KEY", resource="ASR_RESOURCE_ID")
MAX_BYTES = 16000 * 2 * 185  # 最长约 3 分钟
FINAL_WAIT = 15


def settings():
    """配置齐全才返回，否则返回 None，页面就只提供打字。"""
    try:
        import websocket  # noqa: F401
    except ImportError:
        return None
    out = {name: os.environ.get(field, "").strip() for name, field in FIELDS.items()}
    return out if all(out.values()) and out["url"].startswith("wss://") else None


def frame(kind, flags, serial, payload, seq=None):
    body = gzip.compress(payload)
    return bytes([0x11, kind << 4 | flags, serial << 4 | 1, 0]) + (b"" if seq is None else struct.pack(">i", seq)) + struct.pack(">I", len(body)) + body


def parse(data):
    """返回 (文字或 None, 是否最后一帧)。服务报错时抛出 RuntimeError。"""
    kind, flags, at = data[1] >> 4, data[1] & 15, (data[0] & 15) * 4
    if flags & 1:
        at += 4
    if kind == 0xF:
        code, = struct.unpack_from(">I", data, at)
        raise RuntimeError(f"语音识别出了问题（{code}），请重试或先打字")
    if kind != 0x9:
        return None, False
    n, = struct.unpack_from(">I", data, at)
    body = data[at + 4:at + 4 + n]
    if data[2] & 15 == 1 and body:
        body = gzip.decompress(body)
    result = (json.loads(body) if body else {}).get("result") or {}
    if isinstance(result, list):
        result = result[0] if result else {}
    return result.get("text"), bool(flags & 2)


class Listener:
    """一段录音。feed 送音频，text 随时可读，finish 等最终结果。"""

    def __init__(self, conf):
        self.id, self.text, self.error, self.size = uuid.uuid4().hex, "", "", 0
        self.q, self.done, self.ws = queue.Queue(), threading.Event(), None
        threading.Thread(target=self._run, args=(conf,), daemon=True).start()

    def feed(self, pcm):
        self.size += len(pcm)
        if self.size <= MAX_BYTES and not self.done.is_set():
            self.q.put(pcm)

    def finish(self):
        self.q.put(None)
        if not self.done.wait(FINAL_WAIT):
            self.error = self.error or "识别超时，请检查网络后重试"
            self.close()
        return self.text

    def close(self):
        self.done.set()
        self.q.put(None)
        try:
            self.ws and self.ws.close()
        except Exception:
            pass

    def _run(self, conf):
        import websocket
        try:
            self.ws = ws = websocket.create_connection(conf["url"], timeout=10, enable_multithread=True, header=[
                "X-Api-App-Key: " + conf["app"], "X-Api-Access-Key: " + conf["key"], "X-Api-Resource-Id: " + conf["resource"], "X-Api-Request-Id: " + str(uuid.uuid4())])
            # 关掉 enable_itn，否则“三千尺”会变成“3000尺”；不开顺滑，保留学生的重复和口误
            ws.send_binary(frame(1, 1, 1, json.dumps(dict(
                user=dict(uid=str(uuid.uuid4())), audio=dict(format="pcm", codec="raw", rate=16000, bits=16, channel=1),
                request=dict(model_name="bigmodel", result_type="full", show_utterances=True, enable_itn=False, enable_punc=True,
                             enable_ddc=False, end_window_size=800, force_to_speech_time=1000))).encode(), 1))
            parse(ws.recv())
            ws.settimeout(60)
            threading.Thread(target=self._send, args=(ws,), daemon=True).start()
            last = False
            while not last and not self.done.is_set():
                data = ws.recv()
                if not data:
                    raise ConnectionError
                text, last = parse(data)
                self.text = (text or "").strip() or self.text
        except RuntimeError as exc:
            self.error = str(exc)
        except Exception as exc:  # 不把地址和请求头带进提示
            if not self.done.is_set():
                self.error = f"语音识别没有连上，可以重试或先打字"
        finally:
            self.close()

    def _send(self, ws):
        try:
            while not self.done.is_set():
                pcm = self.q.get()
                ws.send_binary(frame(2, 0 if pcm else 2, 0, pcm or bytes(640)))
                if not pcm:
                    return
        except Exception:
            pass  # 收的一端会发现断线并报告


@functools.lru_cache(1)
def _icu():
    """Windows 自带的汉字转拼音，不用另装库。"""
    try:
        icu, e = ctypes.WinDLL("icu.dll"), ctypes.c_int(0)
        icu.utrans_openU.restype = ctypes.c_void_p
        t = icu.utrans_openU(ctypes.c_wchar_p("Han-Latin"), -1, 0, None, 0, None, ctypes.byref(e))
        return (icu, t) if t and e.value <= 0 else None
    except (AttributeError, OSError):
        return None


_lock = threading.Lock()


@functools.lru_cache(8000)
def sound(c):
    """带声调的拼音；查不到就返回原字，等于按字比对。"""
    if not _icu():
        return c
    icu, t = _icu()
    b, n, lim, e = ctypes.create_unicode_buffer(c, 64), ctypes.c_int32(len(c)), ctypes.c_int32(len(c)), ctypes.c_int(0)
    with _lock:
        icu.utrans_transUChars(ctypes.c_void_p(t), b, ctypes.byref(n), 64, 0, ctypes.byref(lim), ctypes.byref(e))
    return b.value if e.value <= 0 else c


def same_sound(original, said):
    """把读音相同、只是写法不同的字换成原文的字。读音不同的字不动，仍然会判错。"""
    ref = [c for c in original if c.isalnum()]
    at = [i for i, c in enumerate(said) if c.isalnum()]
    out = list(said)
    for m in difflib.SequenceMatcher(None, [sound(c) for c in ref], [sound(said[i]) for i in at], autojunk=False).get_matching_blocks():
        for j in range(m.size):
            out[at[m.b + j]] = ref[m.a + j]
    return "".join(out)
