# 兰亭趣：古诗文背诵与复述练习 agent

学生背诵原文，或用自己的话说诗的意思。系统找出没掌握的地方，再由 agent 一步步引导学生**自己想起来**，而不是直接给答案。

## 能做什么

- **测试模式**：第一轮独立完成，没有任何提示；交卷、自查之后，agent 再逐处引导修订。
- **辅助记忆模式**：先看原文和画面，再遮住背；卡住时，帮助由少到多。
- **只引用学过的诗**：从诗词知识图谱里找课本中更早出现、同一个字意思也相同的句子，没有就不引。
- **学习报告**：常错的句子和字、复习计划。学生自己打开“记住我常错的地方”才会记录。
- **老师复核**：模型逐句给判断和依据，由老师决定。
- **多人使用**：每个浏览器一个练习码，练到一半关掉也能接着做。

## 对应 Hello-Agents 的哪些内容

| 主题 | 在这个项目里 | 代码 |
|---|---|---|
| agent 循环 | 看情况 → 选动作 → 查诗、看结果 → 再选 → 检查 → 不合格就换 | `harness/tutor.py` |
| 听懂意图再行动 | 分清学生是在背、求助、提问还是泄气 | `harness/coach.py` |
| 工具与检索 | 查诗词知识图谱 | `harness/graph.py` |
| 记忆 | 常错的句子、有用的帮助方式、复习时间 | `harness/memory.py` |
| 上下文 | 每次只给模型当前这一句、用过的帮助和能选的动作 | `harness/tutor.py`、`harness/coach.py` |
| MCP | 三个只读工具，给别的 AI 助手用 | `mcp_server.py` |
| 评测 | 端到端任务、套答案测试、压力测试 | `evals/` |

没有做多智能体：早先比过分工的做法，没有更好，还要多等。也没有训练模型、没有用现成的 agent 框架。

## 快速开始

需要 Python 3.10 以上。

### 1. 先不装模型，直接试背诵

```bash
python serve.py --no-model
```

浏览器会打开 `http://127.0.0.1:8770/`，点“练习”。请用这个地址，不要改成 `localhost`。Windows 可以双击 `start.cmd`，macOS 和 Linux 可以运行 `sh start.sh`；这两种会同时尝试启动模型，没有模型时背诵照常能用。

### 2. 接上模型，才能练复述

没有模型时，背诵的引导改用固定规则。两种办法选一种：先把 `.env.example` 复制成 `.env`，再填写。

**办法一：用接口。** 任何兼容 OpenAI `/chat/completions` 的服务都行，填 `LLM_MODEL_ID`、`LLM_API_KEY`、`LLM_BASE_URL`（写到 `/v1` 这一级，不带 `/chat/completions`）。学生复述的文字会发给这家服务，可能收费。

**办法二：用本机模型**，文字不出电脑。

1. 从 [llama.cpp 的发布页](https://github.com/ggml-org/llama.cpp/releases) 下载适合自己系统的程序，解压到 `runtime/`，让 `runtime/llama-server`（Windows 是 `llama-server.exe`）存在；已经装在 PATH 里也可以。
2. 从 [ggml-org/Qwen3.5-4B-GGUF](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF) 下载 `Qwen3.5-4B-Q4_K_M.gguf`（约 3 GB），放进 `models/`。
3. 运行 `python serve.py`。

自动选择的显卡是英伟达、空闲显存 4.8 GB 以上的，否则用处理器，判断一次复述可能要一两分钟。

### 3. 可选功能

```bash
pip install -r requirements.txt
```

装好后可以用摄像头专注情况和老师评分统计，也能运行 `main.ipynb`。语音输入还要在 `.env` 里填豆包语音识别的配置。

## 使用示例

[main.ipynb](main.ipynb) 从头演示一遍：核对背诵、查学过的诗、agent 引导、MCP 工具、评测结果。里面保存了一次真实运行的输出，不运行也能看。

也可以双击 [web/showcase.html](web/showcase.html)，看 agent 每一步是怎么想的。

代码里这样用：

```python
import serve
from harness.modes import Practice

poem = next(p for p in serve.LIB["recite"] if p["title"] == "次北固山下")
p = Practice(poem, "test", "recite", client=None, agent=True)  # client=None：不用模型，按规则引导
half = "客路青山外，行舟绿水前。潮平两岸阔，风正一帆悬。"
p.submit(half)       # 独立完成
p.review(half)       # 自己检查后再交
print(p.question)    # 这时才开始引导
p.answer("海日生残夜")
print(p.question)
```

## 怎么设计的

- **对错不由 agent 决定。** 背诵由代码逐字比对；复述由单独的评分步骤判断，判“对”必须引用学生原话。
- **代码管住 agent 能做什么。** 用过的方法不再给，没查到诗就不能引诗，没有试过就不给整句。这些靠程序保证，不靠提示词。
- **小模型只做选择，不写话。** 试过让 4B 模型自己写引导，经常说漏答案，后来改成它选方法、程序组句子。

| 部分 | 做什么 | 在哪里 |
|---|---|---|
| 前端 | 网页，只管显示和输入 | `web/` |
| 后端 | 接口、练习规则、排队用模型 | `serve.py`、`harness/` |
| 数据库 | SQLite，自动建在 `data/lantingqu.db` | `harness/db.py` |

更多说明：[引导 agent](docs/引导Agent.md)、[教学设计](docs/教学设计.md)、[评测方案](docs/评测方案.md)、[评测结论](docs/评测结论.md)。

## 评测

31 个任务，每种做法各跑 3 遍，看“3 遍都做到”的有几个：

| 做法 | 3 遍都做到 |
|---|---|
| 只用规则 | 26 / 31 |
| **agent（现在的做法）** | **29 / 31** |
| agent，但不限制它能选什么 | 25 / 31 |

任务少，多数由 AI 编写，改程序时也看过结果，所以**这不是准确率，也不说明学生学得更好**。

```bash
python -m unittest discover -s tests     # 自动测试，不需要模型
python evals/agent_eval.py agent 3       # agent 评测，需要本机模型
python evals/load.py recite              # 压力测试，不需要模型
```

`evals/` 里的模型评测固定用本机模型（办法二），这样结果才能和上面的比较。

## 已知局限

- 没有真实中小学生用过，也没有独立的语文老师评过。
- 字义、画面和联想问题由 AI 起草，待老师核对。
- 评分偏严，概括的说法有时会被判成“含糊”。
- 语音分不出同音字；没有用孩子的真实声音和摄像头测过。
- 只接受本机访问，没有 https、正式登录、访问次数限制和自动备份，不能直接放到公网。

## 以后想做的

请语文老师核对内容，找学生试用并隔天复测，再决定要不要改引导方式。

## 数据来源

| 数据 | 说明 |
|---|---|
| [ban-ge/chinese-poetry](https://github.com/ban-ge/chinese-poetry) | 193 篇教材诗词的公版原文、作者、年级和课本页码；项目自主整理部分按 CC BY 4.0，这里做了节选和重排。没有使用第三方译文和注释 |
| [CESA](https://aclanthology.org/2020.aacl-main.37)（Ding 等，AACL 2020） | 检验评分方法用的真实学生简答。只放了汇总结果，没有放原始数据 |
| 米友仁《云山图》，克利夫兰艺术博物馆 1933.220 | CC0，网页背景 |
| 复述题、评测任务 | 自编，由 AI 协助，不是教师标注 |

重新生成图谱（`evals/build_graph.py`）和篇目审核表（`evals/passages.py`）要先把第一项里的 `poems.json` 放到 `data/raw/chinese-poetry/`；平时使用不需要。

## 许可

代码用 [MIT](LICENSE)。上表里的数据按各自的许可。
