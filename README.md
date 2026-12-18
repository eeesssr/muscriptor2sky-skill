# muscriptor2sky-skill

[![PyPI](https://img.shields.io/pypi/v/muscriptor2sky-skill.svg)](https://pypi.org/project/muscriptor2sky-skill/)
[![Python](https://img.shields.io/pypi/pyversions/muscriptor2sky-skill.svg)](https://pypi.org/project/muscriptor2sky-skill/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

把**一个视频链接**变成**一份光遇 15 键琴谱**。

甩个链接过来，剩下的全自动。

```
你：https://www.bilibili.com/video/BV1xxxx
AI：收到，正在下载…
    正在转谱（音频 → MIDI），这首大概要 2 分钟…
    正在转换成光遇琴谱…
    好了 → 晴天.txt
```

## 为什么做这个

[muscriptor2sky](https://github.com/eeesssr/muscriptor2sky) 能把 MIDI 转成琴谱，
[网页版](https://eeesssr.github.io/muscriptor2sky/) 连装都不用装，还能直接存图片到相册。

但真实门槛不在转换，在**前面那一步**：

- 视频怎么下下来？
- 怎么从视频里把音频抠出来？
- mp3 怎么变成 mid？

大部分人就卡在这里。所以这个 skill 把整条链路包起来：
**你只需要给一个链接。**

## 它是怎么做到的

```
视频链接
   │  ① yt-dlp 下载 + ffmpeg 提取音频
   ▼
音频 (mp3)
   │  ② POST https://muscriptor.kyutai.org/transcribe
   ▼
MIDI
   │  ③ muscriptor2sky 转成 15 键琴谱（默认 C 调）
   ▼
光遇琴谱 .txt
   │  ④ 可选：sky2png 渲染成键位谱图片
   ▼
键位谱 PNG（--png）
```

MIDI 转换由 `muscriptor2sky>=1.6.2` 提供，包含 tempo 变化处理、同音高重叠音符配对，以及面向 15 键的旋律与和声优化。

### 关键决定：内置命令行版，不去操作网页

一开始考虑过「让 Agent 打开浏览器，上传文件到 muscriptor 网页，再点下载」。
调研之后发现这完全没必要，而且更脆。

实测 muscriptor 是**浏览器 + 服务端**架构：前端只负责解码音频、上传、渲染，
真正的转谱推理在服务端。浏览器里唯一的上传动作就是一个普通的 HTTP 请求：

```
POST /transcribe   multipart/form-data  (file, 可选 instruments)
->  text/event-stream，逐条推送进度和音符
```

所以直接发同样的请求就能拿到**一模一样**的 MIDI。对比一下：

| | 操作浏览器 | 直接调接口 |
|---|---|---|
| 速度 | 慢（启动、渲染、等待） | 快 |
| 可靠性 | 页面一改版就废 | 接口稳定就行 |
| 无人值守 | 要图形界面 | 完全支持 |
| 出错定位 | 截图猜 | 明确的 HTTP 状态和错误信息 |

结论：内置命令行版。这也让 skill 能在服务器、CI、无头环境里跑。

## 安装

**一条命令**，所有依赖自动装齐（包括自带二进制的 ffmpeg）：

```bash
pip install muscriptor2sky-skill
```

就这一条。不需要单独装 ffmpeg、不需要配 PATH、不需要管理员权限。

> 如果包管理器提示找不到命令，用 `python -m m2s_skill` 代替
> `muscriptor2sky-skill` 即可。

检查环境：

```bash
python -m m2s_skill --check
```

### 装了什么

`pip install` 会顺带装好这三个（你不需要知道它们的存在）：

| 包 | 作用 |
|---|---|
| `muscriptor2sky` | MIDI → 光遇琴谱，以及琴谱 → 图片 |
| `yt-dlp` | 从视频链接下载 |
| `imageio-ffmpeg` | 音频转码，**自带静态 ffmpeg 二进制** |
| `Pillow` | 图片导出（`--png`） |

`imageio-ffmpeg` 的 wheel 约 39MB，里面就是一个完整的 ffmpeg 可执行文件。
多花这点体积，换来的是用户完全不用碰系统级安装。

### 从源码装（开发用）

```bash
git clone https://github.com/eeesssr/muscriptor2sky-skill.git
cd muscriptor2sky-skill
pip install -e .
```

## 用法

```bash
# 最简单：一个链接搞定
muscriptor2sky-skill "https://www.bilibili.com/video/BV1xxxx"

# 带曲名（推荐，生成的文件名会好看很多）
muscriptor2sky-skill "https://youtu.be/xxxx" -n "晴天" -a "周杰伦"

# 流行歌只保留钢琴轨，谱面会干净很多
muscriptor2sky-skill "https://youtu.be/xxxx" -n "晴天" --piano-only

# 本地音频文件也行
muscriptor2sky-skill song.mp3 -n "曲名"

# 已经是 MIDI 了？直接跳过前两步
muscriptor2sky-skill song.mid -n "曲名"

# 先看看环境齐不齐
muscriptor2sky-skill --check
```

### 参数

| 参数 | 说明 |
|---|---|
| `-o, --out-dir` | 输出目录，默认当前目录 |
| `-n, --name` | 曲名，默认取文件名 |
| `-a, --author` | 作者 |
| `--transcribed` | 转谱者署名，默认留空 |
| `--pitch-level` | 定调 0-11，**默认 0 = C 调（游戏默认，推荐）** |
| `--max-poly` | 同时发音上限，0 = 不限 |
| `--grid` | 量化网格（拍），默认 0.25 |
| `--piano-only` | 只保留钢琴轨 |
| `--preview` | 额外打印简谱预览（**默认不打印**） |
| `--png` | 额外导出键位谱图片（**默认不导出**） |
| `--png-mode` | `keys` 键位谱（默认）/ `numbers` 数字谱 |
| `--png-light` | 图片白底，适合打印 |
| `--png-max-rows` | 每张图最多几行，默认 8；0 = 单张长图 |
| `--quiet` | 只输出结果路径 |
| `--check` | 只检查环境 |

### 默认只出一份 .txt

工具默认只做「把歌变成琴谱」这一件事，产出只有一个 `.txt`。
简谱预览和图片都**不会自动生成** —— 用户没要求就不做。

需要时再加参数：

| 用户这么说 | 加什么 |
|---|---|
| 「给我看看简谱」 | `--preview` |
| 「想要图片」「打印出来」 | `--png` |
| 「要简谱的图」 | `--png --png-mode numbers` |

### 图片导出

有些场景发 `.txt` 不合适 —— 对方没装 SkyStudio、想打印、想直接发群。
加 `--png` 会出图片：

```bash
muscriptor2sky-skill "https://www.bilibili.com/video/BV1xxxx" -n "晴天" --png
```

默认是**键位谱**：每个时间点画一个 5×3 方格，亮格就是要按的键。
5×3 就是游戏里 15 键乐器的真实排布，不用认简谱也能照着弹：

```
 1   2   3   4   5
 6   7   1'  2'  3'
 4'  5'  6'  7'  1''
```

想要简谱就用 `--png-mode numbers`。长曲子会自动按 8 行一张拆开，
发微信不会被压糊。

## 作为 AI skill 使用

仓库根目录的 [`SKILL.md`](SKILL.md) 是给 AI Agent 读的说明书，
包含什么时候该用它、怎么调用、出错怎么办。

把它放进你的 skills 目录，Agent 就会在用户发链接时自动调用。

## 平台支持情况

实测（2026-12）：

| 平台 | 链接可解析 | 纯音频流 | 需要 ffmpeg | 实测结果 |
|---|---|---|---|---|
| B站 | ✓ | ✓ 有 m4a | 需要（转 mp3） | 跑通，64 秒 |
| 小红书 | ✓ | ✗ 只有 mp4 | 需要（抽音轨+转码） | 跑通，56 秒 |
| YouTube | ✓ | ✓ | 需要（转 mp3） | 同上 |
| 抖音 | 视情况 | ✗ 多数只有 mp4 | 需要 | 同小红书 |

同一首歌（《愿与愁》）用 B站和小红书两个链接分别跑，
转出来的简谱开头高度一致，说明转谱是准确的：

```
B站:      0.00s [4 3' 6']   0.29s [1' 4']   0.49s [3' 4']   0.69s [1' 1'']
小红书:   0.00s [4 6 3']    0.22s [1 4']    0.44s 3'        0.65s [1' 1'']
```

> 之所以两行不完全一样，是因为转谱模型对同一段音频的两次推理会有细微差异，
> 加上小红书视频可能有裁剪/变速。主体旋律是一致的。

**注意**：视频平台的规则经常变，链接解析依赖 `yt-dlp` 的更新。
如果某个平台突然下不了，先 `pip install -U yt-dlp`。

## 输出

```
已生成光遇琴谱：/path/to/晴天.txt

源音符 1842 → 输出音符 1120
移调 +2 半音    bpm 128.0
映射：精确 890 / 八度折叠 180 / 半音吸附 50 / 同键合并 40 / 超复音丢弃 0
主旋律保留 620/620（100.0%）
定调 pitchLevel = 0（C 调，游戏默认，直接能弹）
格式自检：UTF-16LE(BOM) | 音符 1120 | 最大复音 3 | 时长 214.5s
图片：8 张（晴天-1.png … 晴天-8.png）
总耗时 143.2 秒
```

生成的 `.txt` 是 SkyStudio 谱面规范（UTF-16LE + BOM），
可以直接导入 SkyStudio 或各种光遇自动弹琴工具。
加了 `--png` 的话还会多出一组键位谱图片，照着图片就能弹。

## 常见问题

**转出来音不对？**
音频质量差、或者混了太多乐器。试试 `--piano-only`，或者换个更干净的音源。

**转谱很慢？**
一首歌 1-5 分钟是正常的，转谱模型本身就不快。进度会实时打印。

**服务繁忙？**
muscriptor 是免费公共服务，会限流。skill 会自动重试两次；
一直失败就用[网页版](https://muscriptor.kyutai.org/)手动转。

**视频下不下来？**
需要登录的视频（私密、会员）下不了，让用户自己导出音频。

## 相关

- [muscriptor2sky](https://github.com/eeesssr/muscriptor2sky) — 转换核心，MIDI → 琴谱 → 图片
- [muscriptor2sky 网页版](https://eeesssr.github.io/muscriptor2sky/) — 浏览器里直接转，也能导出键位谱图片
- [MuScriptor](https://muscriptor.kyutai.org/) — 音频转 MIDI 服务（Kyutai）
- [SkyStudio](https://play.google.com/store/apps/details?id=com.Maple.SkyStudio) — 光遇琴谱编辑器标准

## 许可

[MIT](LICENSE)

本项目只做格式转换，不附带任何乐谱。转谱他人作品请自行确认授权。
本项目为独立第三方工具，与 Kyutai 无关联，未获其背书。
