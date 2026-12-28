"""本地模型的启动与调用。模型只监听本机回环地址，复述内容不出本机。"""
import contextlib, json, os, secrets, shutil, socket, subprocess, time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = "llama-server.exe" if os.name == "nt" else "llama-server"
SERVER = Path(os.environ.get("RT_SERVER") or shutil.which("llama-server") or ROOT / "runtime" / EXE).resolve()
WEIGHTS = Path(os.environ.get("RT_MODEL") or next(iter(sorted((ROOT / "models").glob("*.gguf"))), ROOT / "models" / "Qwen3.5-4B-Q4_K_M.gguf")).resolve()
MODEL = "Qwen3.5-4B-Q4_K_M"
SLOTS = 4
THREADS = str(min(10, os.cpu_count() or 4))


class Client:
    """temperature 和 seed 固定在 client 上，一个 client 对应一次重复实验。"""
    model, where = MODEL, "本机"

    def __init__(self, port, key, seed=7, temperature=0.0):
        self.port, self.key, self.seed, self.temperature = port, key, seed, temperature

    def with_seed(self, seed):
        return Client(self.port, self.key, seed, self.temperature)

    def chat(self, messages, schema, max_tokens=320, timeout=180):
        """返回 (解析后的 JSON 或 None, 元数据)。失败不抛出，由上层决定怎么处理。"""
        body = dict(model=MODEL, temperature=self.temperature, seed=self.seed, max_tokens=max_tokens, stream=False,
                    messages=messages, response_format=dict(type="json_object", schema=schema))
        meta, start, out = dict(tokens=0), time.perf_counter(), None
        conn = HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request("POST", "/v1/chat/completions", json.dumps(body, ensure_ascii=False).encode(),
                         {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            r = conn.getresponse()
            data = json.loads(r.read())
            if r.status != 200:
                raise ValueError(f"HTTP {r.status}: {str(data)[:200]}")
            meta["tokens"] = data["usage"]["total_tokens"]
            choice = data["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError("输出被截断")
            out = json.loads(choice["message"]["content"])
        except (OSError, HTTPException, ValueError, KeyError) as exc:
            meta["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            conn.close()
            meta["seconds"] = round(time.perf_counter() - start, 3)
        return out, meta


def pick_device(wait=float(os.environ.get("RT_GPU_WAIT", 0))):
    """显存够就用 GPU；别的任务占着显存时先等 wait 秒，仍不够就退回 CPU，不去抢。"""
    if os.environ.get("RT_DEVICE") == "cpu":
        return "cpu", ["-ngl", "0", "-t", THREADS]
    device = os.environ.get("RT_DEVICE") or _find_gpu()
    if not device:
        return "cpu", ["-ngl", "0", "-t", THREADS]
    deadline = time.time() + wait
    while _gpu_free() < 4800:
        if time.time() >= deadline:
            return "cpu", ["-ngl", "0", "-t", THREADS]
        time.sleep(3)
    return "gpu", ["-dev", device, "-ngl", "99"]


def _find_gpu():
    """按名字找独立显卡。编号会随驱动和开机状态变化，写死可能选到很慢的集成显卡。"""
    try:
        out = subprocess.run([str(SERVER), "--list-devices"], cwd=SERVER.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf8", errors="replace", timeout=30,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return next((line.split(":")[0].strip() for line in out.splitlines() if ": NVIDIA" in line), None)


def _gpu_free():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0


@contextlib.contextmanager
def engine(log_path):
    for path, what in ((SERVER, "推理程序 llama-server（RT_SERVER）"), (WEIGHTS, "模型文件（RT_MODEL）")):
        if not path.is_file():
            raise FileNotFoundError(f"没有找到{what}：{path}。安装办法见 README")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    key = secrets.token_hex(24)
    device, flags = pick_device()
    print("推理设备:", device, flush=True)
    args = [str(SERVER), "-m", str(WEIGHTS), "--alias", MODEL, "--host", "127.0.0.1", "--port", str(port),
            "--offline", "--no-webui", "--no-slots", "--reasoning", "off", "--api-key", key,
            *flags, "-c", str(4096 * SLOTS), "-np", str(SLOTS)]
    with open(log_path, "w", encoding="utf8") as log:
        proc = subprocess.Popen(args, cwd=SERVER.parent, stdout=log, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError("llama-server 启动失败，见 " + str(log_path))
                c = HTTPConnection("127.0.0.1", port, timeout=2)
                try:
                    c.request("GET", "/health")
                    if c.getresponse().status == 200:
                        break
                except (OSError, HTTPException):  # 服务还没监听时，本机偶尔会连到自己，收到不成样的回应
                    pass
                finally:
                    c.close()
                time.sleep(0.5)
            else:
                raise TimeoutError("模型加载超时")
            yield Client(port, key)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=20)
