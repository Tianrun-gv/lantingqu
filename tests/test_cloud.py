import json, os, sys, threading, unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness import arms, cloud

SCHEMA = arms._obj(word=arms._s(2), result=dict(type="string", enum=["对", "错"]))


class Cloud(unittest.TestCase):
    """用本机的假服务代替真模型，不联网、不花钱。"""

    def setUp(self):
        self.seen, self.replies = [], []
        case = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                case.seen.append((self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                code, body, *head = case.replies.pop(0)
                self.send_response(code)
                for k, v in head:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(json.dumps(body, ensure_ascii=False).encode())
        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        self.c = cloud.Client(dict(url=self.url, model="m", key="secret-key"))

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def ok(self, content, reason="stop"):
        return 200, dict(usage=dict(total_tokens=5), choices=[dict(finish_reason=reason, message=dict(content=content))])

    def ask(self):
        return self.c.chat([dict(role="user", content="x")], SCHEMA)

    def test_good_answer_is_trimmed_to_schema(self):
        self.replies = [self.ok('{"word":"太长了","result":"对","多余":1}')]
        self.assertEqual(self.ask()[0], dict(word="太长", result="对"))
        self.assertNotIn("maxLength", json.dumps(self.seen[0][1]))

    def test_bad_format_is_a_failure(self):
        for content in ('{"word":"a"}', '{"word":"a","result":"也许"}', "不是 JSON", "[]"):
            self.replies = [self.ok(content)] * 2
            out, meta = self.ask()
            self.assertIsNone(out)
            self.assertIn("error", meta)

    def test_limit_is_not_retried_and_key_never_shows(self):
        self.replies = [(429, dict(error=dict(code="SetLimitExceeded", message="secret-key")))]
        out, meta = self.ask()
        self.assertEqual((out, len(self.seen)), (None, 1))
        self.assertIn("SetLimitExceeded", meta["error"])
        self.assertNotIn("secret-key", json.dumps(meta))

    def test_busy_is_retried_once(self):
        self.replies = [(503, {}), self.ok('{"word":"a","result":"错"}')]
        out, meta = self.ask()
        self.assertEqual((out["result"], len(self.seen)), ("错", 2))
        self.assertNotIn("error", meta)

    def test_redirect_is_refused(self):
        self.replies = [(302, {}, ("Location", self.url + "/other"))]
        self.assertIsNone(self.ask()[0])
        self.assertEqual(len(self.seen), 1)

    def env(self, url):
        return mock.patch.dict(os.environ, dict(LLM_BASE_URL=url, LLM_MODEL_ID="m", LLM_API_KEY="secret-key"))

    def test_only_https_or_this_computer(self):
        for url, good in (("https://a.example/v1", True), (self.url, True), ("http://a.example/v1", False), ("http://127.0.0.1.a.example/v1", False), ("", False)):
            with self.env(url):
                self.assertEqual(bool(cloud.settings()), good, url)

    def test_service_without_schema_gets_it_in_the_prompt(self):
        self.replies = [(400, {}), self.ok('{"ok":"好"}'), self.ok('{"word":"a","result":"错"}')]
        with self.env(self.url):
            self.c, why = cloud.ready()
        self.assertEqual(why, "")
        self.assertEqual(self.ask()[0]["result"], "错")
        sent = self.seen[-1][1]
        self.assertEqual(sent["response_format"], dict(type="json_object"))
        self.assertIn("JSON Schema", sent["messages"][-1]["content"])
        self.assertNotIn("thinking", sent)


if __name__ == "__main__":
    unittest.main()
