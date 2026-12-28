# 兰亭趣：古诗文背诵与复述练习 agent

学生背诗，或者用自己的话说诗的意思。卡住了，agent 不直接给答案，而是用画面、联想和学过的诗，**帮他自己想起来**。

![兰亭趣首页](docs/images/banner.jpg)

模型在本机运行，也可以换成联网的接口。不装模型，也能练背诵。

## 看它怎么帮学生

**背诵**：学生说“好难啊，我记不住”，agent 听出他泄气了，先安慰一句，再给一幅画面，让他自己把诗句想起来。

![背诵引导演示](docs/images/demo.gif)

**复述**：学生把“疑”当成了“怀疑”。agent 去图谱里查到他学过的“疑是银河落九天”，请他比一比两个“疑”。

![复述引导](docs/images/retell.jpg)

以上都是真实模型的运行画面，学生的话是演示时输入的。

## 看看页面

| 选一首诗，背诵或复述 | 诗词图谱：这个字以前在哪首诗里学过 |
|---|---|
| ![选篇](docs/images/home.jpg) | ![诗词图谱](docs/images/graph.jpg) |
| **学习报告：常错的地方（示例数据）** | **老师复核：模型给依据，老师来决定** |
| ![学习报告](docs/images/report.jpg) | ![老师复核](docs/images/review.jpg) |

## 能做什么

| 功能 | 说明 |
|---|---|
| 测试模式 | 第一轮独立完成，没有任何提示；交卷、自查之后，才逐处引导修订 |
| 辅助记忆 | 先看原文和画面，再遮住背；卡住时，帮助由少到多 |
| 学习报告 | 常错的句子和字、复习计划。学生自己打开“记住我常错的地方”才会记录 |
| 老师复核 | 逐句给判断和学生原话作依据，由老师决定 |
| 多人使用 | 每个浏览器一个练习码，练到一半关掉也能接着做 |

## 五分钟试一下

需要 Python 3.10 以上。先不装模型，直接试背诵：

```bash
git clone https://github.com/Tianrun-gv/lantingqu.git
cd lantingqu
python serve.py --no-model
```

浏览器会打开 `http://127.0.0.1:8770/`，点“练习”。请用这个地址，不要改成 `localhost`。没有模型时，背诵的引导改用固定规则。

练复述、用上 agent，要先[接上模型](#接上模型)。不想运行，可以直接看 [main.ipynb](main.ipynb)，里面存着一次真实运行的结果。

## agent 怎么工作

```mermaid
flowchart TD
  A[学生的话] --> B[核对对错]
  B -->|对了| N[下一句]
  B -->|没背出来，或说错了| C[agent 看情况<br>在说什么、卡在哪]
  C --> D[从现在能选的动作里选一个]
  D -->|查诗| G[(诗词图谱<br>只找学过的)]
  G -->|看了结果再选| D
  D --> E[代码检查<br>有没有漏答案、重复]
  E -->|不合格，换一个| D
  E -->|合格| F[程序组句子，说给学生听]
  F --> A
```

- **对错不由 agent 决定。** 背诵由代码逐字比对；复述由单独的评分步骤判断，判“对”必须引用学生原话。
- **代码管住 agent 能做什么。** 用过的方法不再给，没查到诗就不能引诗，没有试过就不给整句。这些靠程序保证，不靠提示词。
- **小模型只做选择，不写话。** 试过让 4B 模型自己写引导，经常说漏答案，后来改成它选方法、程序组句子。
- **只引用学过的诗。** 早先的版本会给一年级学生引四年级的诗，所以做了图谱：课本里更早出现、同一个字意思也相同，才能引。

## 结构

```mermaid
flowchart LR
  W[网页] --> S[后端<br>Python]
  S --> D[(SQLite)]
  S --> R[背诵比对]
  S --> T[引导 agent]
  S --> J[复述评分]
  T --> K[(诗词图谱<br>200 篇、85 个字义)]
  T & J --> M[本机模型 Qwen3.5-4B<br>或联网接口]
  X[别的 AI 助手] -->|MCP| Y[三个只读工具]
  Y --> R & K
```

| 从哪里看代码 | 内容 |
|---|---|
| [harness/tutor.py](harness/tutor.py) | 复述引导 agent：选动作、查诗、检查、换方法 |
| [harness/coach.py](harness/coach.py) | 背诵引导 agent：先听懂学生在求助、提问还是泄气 |
| [harness/graph.py](harness/graph.py) | 诗词图谱 |
| [harness/memory.py](harness/memory.py) | 长期记忆：常错的句子、有用的帮助、复习时间 |
| [harness/modes.py](harness/modes.py) | 两种练习模式和背诵比对 |
| [mcp_server.py](mcp_server.py) | 给别的 AI 助手用的 MCP 工具 |
| [serve.py](serve.py) | 后端接口 |
| [evals](evals) | 评测题和脚本 |

主题参照 [Hello-Agents](https://github.com/datawhalechina/hello-agents) 的课程：agent 循环、工具、记忆、上下文、MCP 和评测。没有做多智能体：早先比过分工的做法，没有更好，还要多等。

## 测试结果

| 测什么 | 结果 | 要知道的 |
|---|---|---|
| 引导任务，3 遍都做到 | **agent 29/31**，只用规则 26/31，不限制动作的 agent 25/31 | 任务多数由 AI 编写，改程序时也看过结果 |
| 判断复述对不对 | 33/34，只比字面相似度 19/34 | 例子由 AI 编写，说反的 8 句，相似度一句也没发现 |
| **真实大学生简答，和人工评分的一致程度** | **0.58，和相似度差不多，两位人工之间是 0.89** | **还不行，所以不能直接用来定成绩** |
| 30 人同时交复述 | 一半人 20 秒内拿到，最久 37 秒，没有出错 | 一台笔记本的显卡，学生由程序模拟 |

**没有真实学生用过，也没有证据说它能让学生记得更牢。**

详细的数字、口径和失败的尝试：[评测结论](docs/评测结论.md)、[引导 agent](docs/引导Agent.md)。为什么这样教：[教学设计](docs/教学设计.md)。

```bash
python -m unittest discover -s tests     # 自动测试，不需要模型
python evals/agent_eval.py agent 3       # agent 评测，需要本机模型
python evals/load.py recite              # 压力测试，不需要模型
```

## 接上模型

两种办法选一种：先把 `.env.example` 复制成 `.env`，再填写。

**办法一：用接口。** 任何兼容 OpenAI `/chat/completions` 的服务都行，填 `LLM_MODEL_ID`、`LLM_API_KEY`、`LLM_BASE_URL`（写到 `/v1` 这一级，不带 `/chat/completions`）。学生复述的文字会发给这家服务，可能收费。

**办法二：用本机模型**，文字不出电脑。

1. 从 [llama.cpp 的发布页](https://github.com/ggml-org/llama.cpp/releases) 下载适合自己系统的程序，解压到 `runtime/`，让 `runtime/llama-server`（Windows 是 `llama-server.exe`）存在；已经装在 PATH 里也可以。
2. 从 [ggml-org/Qwen3.5-4B-GGUF](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF) 下载 `Qwen3.5-4B-Q4_K_M.gguf`（约 3 GB），放进 `models/`。
3. 运行 `python serve.py`。

自动选择的显卡是英伟达、空闲显存 4.8 GB 以上的，否则用处理器，判断一次复述可能要一两分钟。

Windows 可以双击 `start.cmd`，macOS 和 Linux 可以运行 `sh start.sh`。

`evals/` 里的模型评测固定用本机模型（办法二），这样结果才能和上面的比较。

### 可选功能

```bash
pip install -r requirements.txt
```

装好后可以用摄像头专注情况和老师评分统计，也能运行 `main.ipynb`。语音输入还要在 `.env` 里填豆包语音识别的配置。

### 在代码里用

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

## 已知局限

- 没有真实中小学生用过，也没有独立的语文老师评过。
- 字义、画面和联想问题由 AI 起草，待老师核对。
- 介于对错之间的说法，小模型判得不稳：“怀疑地上有霜”，同一句多判几次，有时算对，有时算错。概括的说法有时会被判成“含糊”。所以留了老师复核。
- 语音分不出同音字；没有用孩子的真实声音和摄像头测过。
- 只接受本机访问，没有 https、正式登录、访问次数限制和自动备份，不能直接放到公网。

## 数据来源

| 数据 | 说明 |
|---|---|
| [ban-ge/chinese-poetry](https://github.com/ban-ge/chinese-poetry) | 193 篇教材诗词的公版原文、作者、年级和课本页码；项目自主整理部分按 CC BY 4.0，这里做了节选和重排。没有使用第三方译文和注释 |
| [CESA](https://aclanthology.org/2020.aacl-main.37)（Ding 等，AACL 2020） | 检验评分方法用的真实学生简答。只放了汇总结果，没有放原始数据 |
| 米友仁《云山图》，克利夫兰艺术博物馆 1933.220 | CC0，网页背景，截图里也有 |
| 复述题、评测任务 | 自编，由 AI 协助，不是教师标注 |

重新生成图谱（`evals/build_graph.py`）和篇目审核表（`evals/passages.py`）要先把第一项里的 `poems.json` 放到 `data/raw/chinese-poetry/`；平时使用不需要。

## 许可

代码用 [MIT](LICENSE)。上表里的数据按各自的许可。
