"""通过接口使用的大模型，要兼容 OpenAI 的 /chat/completions。接口和 engine.Client 一样，流程代码不用关心背后是哪个模型。

地址、模型名和密钥从环境变量或 .env 读取，不出现在日志和报错里。
用联网的服务时，学生的复述文字会离开本机，并可能按用量计费。姓名、编号和年级不会发送。"""
import json, os, time, urllib.error, urllib.request
from urllib.parse import urlsplit

FIELDS = dict(url="LLM_BASE_URL", model="LLM_MODEL_ID", key="LLM_API_KEY")
LOCAL = ("127.0.0.1", "localhost", "::1")


def settings():
    """配置齐全才返回，否则返回 None。除了本机的服务，只接受 https，免得密钥和作答在路上被看到。"""
    out = {name: os.environ.get(field, "").strip() for name, field in FIELDS.items()}
    at = urlsplit(out["url"])
    return out if all(out.values()) and (at.scheme == "https" or at.scheme == "http" and at.hostname in LOCAL) else None


def fit(value, schema):
    """核对输出的格式。云端不保证一定守格式，不合格就当作失败；超长的字段截短。"""
    if "anyOf" in schema:
        for s in schema["anyOf"]:
            try:
                return fit(value, s)
            except ValueError:
                pass
        raise ValueError("不符合任何一种动作")
    if schema["type"] == "object":
        if not isinstance(value, dict) or set(schema["required"]) - set(value):
            raise ValueError("缺少字段")
        return {k: fit(value[k], s) for k, s in schema["properties"].items()}
    if not isinstance(value, {"string": str, "integer": int}[schema["type"]]) or "enum" in schema and value not in schema["enum"]:
        raise ValueError("字段取值不对")
    return value[:schema["maxLength"]] if "maxLength" in schema else value


def strip(schema):
    """云端的格式约束不支持 maxLength，去掉后由 fit 处理。"""
    if isinstance(schema, dict):
        return {k: strip(v) for k, v in schema.items() if k != "maxLength"}
    return [strip(x) for x in schema] if isinstance(schema, list) else schema


def ready():
    """能用就返回 Client，否则返回 (None, 原因)。会发一次很短的请求，不含学生内容。"""
    conf = settings()
    if not conf:
        return None, "没有找到配置"
    c = Client(conf)
    ok = dict(type="object", additionalProperties=False, properties=dict(ok=dict(type="string", enum=["好"])), required=["ok"])
    for c.strict in (True, False):  # 有的服务不支持按格式约束输出，就把格式写进提示词
        out, meta = c.chat([dict(role="user", content="请回复好")], ok, 20, timeout=30)
        if out:
            return c, ""
        if not meta.get("error", "").startswith(("HTTP 400", "HTTP 422")):
            break
    return None, "账号的用量上限到了" if "SetLimit" in meta.get("error", "") else meta.get("error", "未知错误")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None  # 不把密钥和作答带到别的地址


class Client:
    def __init__(self, conf, temperature=0.0):
        self.conf, self.model, self.temperature = conf, conf["model"], temperature
        self.where = "本机" if urlsplit(conf["url"]).hostname in LOCAL else os.environ.get("LLM_NAME") or "联网的模型"
        self.strict = True  # 服务支不支持 json_schema，由 ready 试出来
        self.open = urllib.request.build_opener(NoRedirect).open

    def with_seed(self, seed):
        return self

    def chat(self, messages, schema, max_tokens=320, timeout=40):
        """返回 (符合格式的 JSON 或 None, 元数据)。网络或限流问题重试一次，失败不抛出。"""
        want = dict(type="json_schema", json_schema=dict(name="answer", strict=True, schema=strip(schema))) if self.strict else dict(type="json_object")
        if not self.strict:
            messages = messages + [dict(role="system", content="只输出一个 JSON 对象，要符合这个 JSON Schema：" + json.dumps(schema, ensure_ascii=False))]
        extra = dict(thinking=dict(type="disabled")) if (urlsplit(self.conf["url"]).hostname or "").endswith(".volces.com") else {}  # 火山方舟才有的开关
        body = json.dumps(dict(model=self.model, temperature=self.temperature, max_tokens=max(600, max_tokens * 2), messages=messages, response_format=want, **extra), ensure_ascii=False).encode()
        meta, start, out = dict(tokens=0), time.perf_counter(), None
        for attempt in range(2):
            meta.pop("error", None)
            try:
                req = urllib.request.Request(self.conf["url"].rstrip("/") + "/chat/completions", body, {"Content-Type": "application/json", "Authorization": "Bearer " + self.conf["key"]})
                with self.open(req, timeout=timeout) as r:
                    data = json.loads(r.read())
                meta["tokens"] += data["usage"]["total_tokens"]
                choice = data["choices"][0]
                if choice["finish_reason"] != "stop":
                    raise ValueError("输出被截断或被拦下")
                out = fit(json.loads(choice["message"]["content"]), schema)
                break
            except urllib.error.HTTPError as exc:
                try:
                    code = str(json.loads(exc.read()).get("error", {}).get("code", ""))[:60]
                except (ValueError, AttributeError, OSError):
                    code = ""
                meta["error"] = f"HTTP {exc.code} {code}".strip()
                if exc.code != 429 and exc.code < 500 or "SetLimit" in code:  # 用量上限到了，重试没有用
                    break
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                meta["error"] = type(exc).__name__ + (f": {exc}" if type(exc) is ValueError else "")
            if not attempt:
                time.sleep(1)
        meta["seconds"] = round(time.perf_counter() - start, 3)
        return out, meta
