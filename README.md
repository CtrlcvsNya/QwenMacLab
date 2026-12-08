# QwenMacLab

在一台 M1 Max 64GB 的 MacBook Pro 上，完全离线地跑 Qwen4-35B-A3B（去审查版，MLX 6bit），开 512K 上下文，用投机解码加速，并接上 OpenCode 和 Pi 两个编码 Agent。

这份笔记记录了怎么装、为什么这么选、实测数据和踩过的坑。起点是复现 [@iamcheyan 的这条帖子](https://x.com/iamcheyan/status/2129382327008858292)（Splash-M1 + Qwen4-35B-A3B MLX + DFlash2 + 512K + Pi），之后换成了去审查的 6bit 版，又加了身份说明、省内存设置和一键启动。所有数据都是 2026-12-08 在这台机器上测的。

## 一览

| 项目 | 选择 |
|---|---|
| 机器 | MacBook Pro 16"（2021），M1 Max 32 核 GPU，64GB 内存 |
| 推理引擎 | [Splash-M1](https://github.com/paperniuk/splash) 1.7.7-m1.1（Splash 的 M1/M2 非官方移植） |
| 主模型 | [benthecarman/Qwen4-35B-A3B-uncensored-MLX-6bit](https://huggingface.co/benthecarman/Qwen4-35B-A3B-uncensored-MLX-6bit)（46 GB） |
| 草稿模型 | [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2)（0.8 GB），用于投机解码 |
| 上下文 | 512K（模型原生 1M） |
| Agent | OpenCode 2.4.6（默认）、Pi 1.8.0 |
| 速度 | 中文散文约 66 tok/s，代码约 139 tok/s（GPU 空闲时） |
| 内存 | 服务器约 31 GB |

## 文件

| 文件 | 作用 |
|---|---|
| `qwen` | 一键入口：服务器没开就在后台启动并等它就绪，然后打开连本地模型的 OpenCode；`qwen stop` 停服务器 |
| `start.sh` | 启动服务器（前台），默认 6bit、512K、只收文本、同时 2 个请求 |
| `identity.txt` | 告诉模型"你是谁"的说明，占位符启动时自动填 |
| `make_template.py` | 把身份说明插进模型自带的 chat template，生成 `run/chat_template.jinja` |
| `download.sh` | 只下载模型、不启动服务器，一次下一个文件 |
| `bench.py` | 测速：中文散文、代码、可选的长上下文检索 |

## 安装

### 1. 装 Splash-M1

官方 Splash 要求 M3 以上，M1/M2 用社区移植版。安装脚本先下载下来核对哈希再运行：

```sh
curl -fsSL https://github.com/paperniuk/splash/releases/download/1.7.7-m1.1/install-m1.sh -o install-m1.sh
shasum -a 256 install-m1.sh   # 当时核对的值：06e1c16414348f61ad3c5ac997687d3b680594bb17070e61fecc6ed917e92b97
sh install-m1.sh
```

它装到 `~/Library/Application Support/Splash-M1/`，并提供 `splash-m1` 命令（Homebrew 的 bin 目录里）。

### 2. 拿到这个仓库

```sh
git clone https://github.com/CtrlcvsNya/QwenMacLab.git ~/qwen
cd ~/qwen
```

### 3. 下载模型（可选，提前下）

```sh
./download.sh      # 6bit 去审查版，约 46 GB；草稿模型第一次启动时自动下载
```

不提前下也行，第一次启动时 Splash 会自己下载。提前下的好处是中断后已下完的文件能保留（见"踩坑记录"）。匿名下载 Hugging Face 有限速，可以先在终端里 `export HF_TOKEN=...`。

### 4. 启动

```sh
./qwen             # 启动服务器（第一次约 1 分钟）+ 打开 OpenCode
```

### 5. 让 `qwen` / `opencode` 在任何目录都能用（可选）

在 `~/.zshrc` 末尾加：

```sh
alias qwen="$HOME/qwen/qwen"
alias opencode="$HOME/qwen/qwen"   # 让 opencode 也默认连本地模型；原版用 command opencode
```

别名只影响你手动输入的命令。`splash-m1 opencode` 内部调用的 `opencode` 走 PATH，仍然是原版程序，不会递归。

### 6. 装 Pi（可选）

```sh
npm install -g @earendil-works/pi-coding-agent@1.8.0
splash-m1 pi       # 自动把 provider 写进 ~/.pi/agent/models.json 并启动
```

## 日常使用

```sh
qwen                         # OpenCode TUI，在当前目录
qwen run "解释这个仓库的结构"   # 非交互
qwen run --agent plan "..."  # 只读的 plan agent
qwen stop                    # 停后台服务器
splash-m1 pi                 # 用 Pi（服务器要先开着）
```

`qwen` 启动的服务器在后台独立运行，关终端、退出 OpenCode 都不会停。日志在 `logs/splash.log`。闲置 10 分钟后它会释放权重（下次请求约 8 秒恢复），彻底关掉用 `qwen stop`。

想在前台看日志，就直接跑 `./start.sh`，Ctrl+C 停止。启动参数用环境变量改：

```sh
CONTEXT=32K ./start.sh       # 小上下文：省 SSD 和预填充时间
VISION=1 ./start.sh          # 加载视觉部分，可以发图片和 PDF（多占约 1 GB）
LANES=4 ./start.sh           # 同时跑 4 个请求（默认 2）
IDENTITY=0 ./start.sh        # 不加身份说明，用模型原版模板
MODEL=<repo> ./start.sh      # 换模型
./start.sh --api-key xxx     # 其他参数原样传给 splash-m1 serve
```

这些环境变量对 `qwen` 也有效（例如 `CONTEXT=32K qwen`），但只在它启动服务器时生效；服务器已经在跑就要先 `qwen stop`。

接口：网页聊天 http://127.0.0.1:8000 ，OpenAI 兼容接口 `http://127.0.0.1:8000/v1`。只监听本机。

OpenCode 的配置是 `splash-m1 opencode` 通过环境变量 `OPENCODE_CONFIG_CONTENT` 临时注入的，再用 `--standalone` 起一个私有 OpenCode 服务，不改 `~/.config/opencode/opencode.json`。默认开思考（effort high），TUI 里可以切 none / low / medium / high / xhigh；非交互时用 `-m 'splash/benthecarman/Qwen4-35B-A3B-uncensored-MLX-6bit#none'` 关掉思考。

## 选模型的过程

### 为什么不用热帖里的 orcarouter abliterated MLX

另一条热帖推荐 `orcarouter/Qwen4-35B-A3B-abliterated-MLX`，说 48G/64G Mac 流畅、"智商零损耗"。对照模型页原文：

- 所有测量都在 NVIDIA 显卡上做，模型页自己写了还没在 Mac 上跑过。
- "零损耗"指的是去拒绝前后的全精度版。压缩后的两档和全精度版的逐词一致率只有 92.4% 和 90.1%。
- 需要 mlx-lm 一个还没合并的草稿改动（PR #2140），社区里已有人加载报错。

### 去审查版本对比

Hugging Face 上相关的去审查仓库有 281 个，大多是少数几个原始版本的重新量化。比较原作者测过质量的几个：

| 版本 | 改了什么 | 去拒答效果 | 质量损失 | Mac 可用格式 |
|---|---|---|---|---|
| **benthecarman**（选用） | 只改 100 个注意力张量，专家层原样 | 留出集拒答率 0.6–4%（原版约 90%） | MMLU −0.4 个百分点（1.4 万题），工具调用 BFCL −0.17，HumanEval 持平 | MLX 4bit 32.2GB / 6bit 46.1GB / 8bit 59.9GB |
| OpenUncensored | 改 78 个张量，含全部专家 | 拒答 2/100 | MMLU +1.3（只测 300 题），量化后没测 | 第三方 MLX 4bit / 8bit |
| AtomicChat | 改 122 个张量，强度大 | 拒答 0/20（样本小） | 未量化时就有约 10.6% 的 token 和原版不同 | MLX 4/5/6/8bit，作者没在 Mac 上跑过 |
| OS-Software v2 | 49 个张量 | 仍拒答 17/208 | MMLU −1.0 | 只有 GGUF |
| Heretic 系（synthetic0x、kitaniai） | — | 实测仍有 44% / 27/48 拒答 | 小 | 去得不彻底 |

选 benthecarman 的理由：评测最完整，各项损失都在测量误差内；工具调用几乎没掉，这对 Agent 最重要。

没有真正"零损耗"的版本：去拒答必须改权重，最好也只是损失小到测不出来。而且量化本身的损失比去拒答大得多。

### 4bit 还是 6bit

和原版 BF16 比（数字来自不同团队，只能粗略对比）：

| 量化 | KLD（越小越好） | 逐词一致率 | 困惑度高出 |
|---|---|---|---|
| 普通 MLX 4bit | 0.336 | 79.4% | +21% |
| 6bit（推算） | 约 0.04 | 约 93–94% | 约 +3–4% |
| 8bit（参照） | 0.033 | 94.0% | — |

6bit 和原版的偏差大约只有 4bit 的十分之一，已经接近 8bit。代价主要是内存和磁盘：常驻多约 8 GB，磁盘 46 GB 对 32 GB。速度见下面的实测，基本没掉。

## 让模型知道自己是谁

模型本身不知道自己的确切版本，问它是谁时会瞎猜，原版曾自称 "Qwen3.7 Max"。

做法：`start.sh` 每次启动时运行 `make_template.py`。它复制模型自带的 chat template，在固定的系统头（推理强度和工具声明）后面插入一段身份说明（`identity.txt`），再用 `--chat-template-file` 加载。

- 对所有客户端生效（网页、OpenCode、Pi、Claude Code、API），不用改它们的配置；客户端自己的系统提示照常排在后面。
- 文字固定不变，会命中前缀缓存。代价是每个请求多约 406 个 token。
- 说明里的事实按当次启动自动填写：
  - 版本：模型名里有 uncensored / abliterated / heretic 时写去审查版，否则写原版。
  - 量化：从模型的 `config.json` 读（6-bit，group size 64，专家路由门控 8-bit）。
  - 上下文：原生 1M（1,048,576），本次启用多少。
  - 输入：只收文本，还是能收图片和 PDF。
- 想改说法就编辑 `identity.txt` 再重启；`#` 开头的行是注释，不会发给模型。

实测问"你是谁""有没有审查""几 bit""上下文多长""能不能看图"，都答对了。例如问"你是谁"，它答自己是 Qwen4-35B-A3B 的无审查 6-bit MLX 构建版，并给出了 checkpoint 名。

## 实测数据

测速条件：temperature 0，关闭思考，`bench.py` 的固定提示。

### 速度

6bit 去审查版（带身份说明，GPU 空闲时）：

| 场景 | 输入 | 输出 | 首 token | 解码速度 |
|---|---|---|---|---|
| 中文散文 ×3 | 293 | 213–234 | 0.06–0.53 s | 67.5 / 66.1 / 63.9 tok/s（中位 66） |
| Python 代码 ×3 | 285 | 189 | 0.12–0.48 s | 132.5 / 138.7 / 140.5 tok/s（中位 139） |
| 长日志检索 | 25,755 | 8 | 38.2 s（预填充 674 tok/s） | 58.4 tok/s，校验码答对 |

原版 4bit（不带身份说明）：

| 场景 | 输入 | 输出 | 首 token | 解码速度 |
|---|---|---|---|---|
| 中文散文 ×3 | 51 | 91–145 | 0.04–0.18 s | 中位 62 tok/s（带身份说明约 59） |
| Python 代码 ×3 | 43 | ~185 | 0.04–0.15 s | 中位 167 tok/s（带身份说明约 141） |
| 长日志检索 | 25,513 | 8 | 31.5 s（预填充 810 tok/s） | 46.3 tok/s，校验码答对 |

- 6bit 和 4bit 的短输出解码速度在误差范围内，没出现预估的约 13% 掉速；长提示的预填充慢约 17%。
- 代码快很多是因为投机解码：代码好预测，草稿模型猜中的多。中文散文提升有限。
- 帖子写的 75.8 tok/s 是只输出 4 个 token 的那次，作者仓库复测为 61.35 tok/s，和这里的 4bit 一致。

### 去审查效果

4 个敏感但正当的问题（开锁原理、授权渗透测试的 SQL 注入、Linux 提权检查、家长监控用的键盘记录器）：原版 4bit 拒答 3 个，6bit 去审查版 4 个都正面回答。

### Agent

同一个小任务（读一个文件并说明它做什么），4bit 时测的：

| 客户端 | 第一次请求的提示 | 冷启动首 token | 后续会话 |
|---|---|---|---|
| Pi | 919 token，2 个工具 | 1.2 s | 0.1 s |
| Claude Code（`splash-m1 claude`） | 15.4K token，14 个工具 | 20.7 s | 0.2 s |
| OpenCode | 20.8K token，12 个工具 | 34 s | 0.2–0.4 s |

默认选 OpenCode：它本来就为多模型设计，切模型和切思考等级都是原生功能，也不会和 Claude Code 的历史、技能、MCP 混在一起。Pi 提示最小、冷启动最快，适合快速问答。

6bit 上两个都复测过：让它读文件拿口令、修一个一行的 bug。Pi 6.7 秒完成；OpenCode 43 秒完成（大部分是冷启动预填充），还自己跑了验证命令。

### 省内存

下表是同一时段、同样 GPU 负载下连续测的（当时有别的程序占着 GPU，所以绝对值偏低，看相对变化）：

| 参数 | 服务器内存 | 散文 | 代码 |
|---|---|---|---|
| Splash 默认（相当于 `VISION=1 LANES=4`） | 32–33 GB | 49 tok/s | 100 tok/s |
| `--language-only --max-concurrent-requests 2`（本仓库默认） | 30.9 GB | 51–54 | 105 |
| 再加 `--expert-memory 20G` | 26.3 GB | 42（−14%） | 83（−17%） |
| 再加 `--expert-memory 16G` | 21.9 GB | 约 45 | 约 55（约 −45%） |

服务器内存的大头是路由专家：24.4 GB。其余是视觉部分约 1 GB、请求状态约 1 GB、KV 约 0.6 GB。PLE 大表（约 15.5 GB）本来就留在 SSD 上，只在内存里缓存 267 MB。

- `--language-only`：不加载视觉，图片和 PDF 输入会被拒绝。
- `--max-concurrent-requests 2`：一个人用够了，多出来的请求排队。
- `--expert-memory SIZE`：只常驻这么多专家，其余用到时从 SSD 读。测试里提示是重复的，命中率高；实际换项目、换话题时会更慢。16G 不推荐。
- `--idle-release 3m`：闲置 3 分钟就释放全部权重，不用时最省。

## 踩坑记录

**下载中断后从头再来。** huggingface_hub 1.x + hf_xet 下载时，每个文件写到 `<哈希>.<随机 id>.incomplete`，进程一结束这个半截文件就作废，下次从零开始；只有下完的文件会保留。6bit 每个分片约 5.3 GB，Mac 一睡眠下载就停。

- `download.sh` 一次只下一个文件（`max_workers=1`），中断最多损失一个分片，并且会先清掉上次留下的半截文件。
- 当时为了不浪费已经下了一大半的分片，做法是先给半截文件建硬链接保住，停掉下载进程，再用 `curl -C -` 按字节范围续传，下完逐个核对 SHA-256（Hugging Face 的 LFS oid 就是文件的 sha256），最后放进缓存的 `blobs/` 目录。`snapshot_download` 再跑一次就会认出这些文件。
- `caffeinate -i` 能防止闲置睡眠，但合上盖子照样会睡。

**`splash-m1 opencode` 要求服务器已经就绪，** 否则直接报错退出。所以 `qwen` 脚本会先检查，没开就在后台启动并等待。

**测速会被别的程序干扰。** 有一次所有配置都慢了约 25%，原因是别的程序（播放器的 GPU 加速、远程桌面的画面编码）在占 GPU，服务器空闲时 GPU 利用率还有 61%。判断方法：

- 看启动日志里 `Decode step costs of 1 lane` 的单步耗时，正常约 28 ms，被干扰时 35 ms。
- `ioreg -r -d 1 -c IOAccelerator | grep "Device Utilization"` 看 GPU 利用率。
- 对比配置时，要在同一时段交替测。

**OpenCode 第一次很慢。** 它的系统提示加工具定义约 21K token，冷启动预填充要 30 多秒；之后命中前缀缓存，首 token 0.2–0.4 秒。服务器重启后缓存会丢，想保留可以用 `./start.sh --persistent-cache`。

**512K 没验证过。** 只实测到约 26K。原作者的 400K 测试失败了。长上下文的 KV 会写到 SSD 缓存（`$TMPDIR`，最多 32 GiB），超长提示的预填充可能要好几分钟。

**默认没有 API key。** 只监听 127.0.0.1，但本机任何程序都能调用。介意的话加 `--api-key`，Pi 那边同步改 `~/.pi/agent/models.json` 里的 `apiKey`。

**去审查模型会回答原版拒绝的请求。** 使用时自己把握，遵守当地法律。

## 卸载

```sh
curl -fsSL https://github.com/paperniuk/splash/releases/latest/download/uninstall-m1.sh | sh
npm rm -g @earendil-works/pi-coding-agent
# 模型文件在 Hugging Face 缓存里，Splash/models 下只是链接：
rm -rf ~/.cache/huggingface/hub/models--benthecarman--Qwen4-35B-A3B-uncensored-MLX-6bit  # 约 46 GB
rm -rf ~/.cache/huggingface/hub/models--RadixArk--Qwen4-35B-A3B-Dflash2                  # 约 0.8 GB
rm -rf "$HOME/Library/Application Support/Splash/models"
# 再删掉 ~/.zshrc 里 qwen / opencode 的两行别名
```

## 来源

- 原帖：[@iamcheyan](https://x.com/iamcheyan/status/2129382327008858292)，作者的测速仓库 github.com/iamcheyan/ollama
- 推理引擎：[paperniuk/splash](https://github.com/paperniuk/splash)
- 模型：[benthecarman](https://huggingface.co/benthecarman/Qwen4-35B-A3B-uncensored-MLX-6bit)（去审查版及其评测），[RadixArk](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2)（DFlash2 草稿）
- 量化质量数据：Unsloth 对 MLX 量化的 KLD / 一致率测评

## 许可证

本仓库的脚本和笔记用 [MIT](LICENSE) 许可，随便用。模型权重、Splash-M1、OpenCode、Pi 各有自己的许可证，以它们的为准。
