# muscriptor2sky-skill

**[v2.2.1](https://github.com/eeesssr/muscriptor2sky-skill/tree/v2.2.1)** · [下载 Skill 包](https://github.com/eeesssr/muscriptor2sky/releases/download/desktop-v2.2.1/muscriptor2sky-skill-2.2.1.zip) · [更新日志](#更新日志) · [转换核心](https://github.com/eeesssr/muscriptor2sky) · [网页版](https://eeesssr.github.io/muscriptor2sky/)

[![PyPI](https://img.shields.io/pypi/v/muscriptor2sky-skill?label=PyPI&logo=pypi&logoColor=white&style=flat&cacheSeconds=300&release=221)](https://pypi.org/project/muscriptor2sky-skill/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/LICENSE)

将视频链接、音频或本地 MIDI 转成光遇 15 键 SkyStudio 琴谱。使用 `--png --png-mode both` 可同时导出格子谱和简谱。默认每行最多 8 格，每种谱各生成一张竖向 PNG。

**安装到支持 Agent Skills 的客户端**

> 帮我安装这个skill：https://github.com/eeesssr/muscriptor2sky-skill

本地 MIDI 直接由 Python 绑定调用 Rust 内核离线转换。音频和视频需要把音频提交到第三方 MuScriptor 转谱服务。只需要本地 MIDI 和琴谱互转时，也可以下载 [Windows 桌面版](https://github.com/eeesssr/muscriptor2sky/releases/tag/desktop-v2.2.1)。

## 旋律与和弦

Skill 2.2.1 使用 2.2.1 及以上的 2.x 转换核心。本地 MIDI 和转谱服务返回的 MIDI 走同一套识别规则，无需增加参数。

- 建议在制作 MIDI 时将两条轨命名为「旋律」和「和弦」，或 `Melody` 和 `Chords`。识别成功后，旋律写入 `1Key`，和弦写入 `2Key`，报告列出各自的音符数。
- 轨名不足时，仅在两条演奏轨分别呈现清晰的单音和重复和弦模式时分层。单轨和分工不明的 MIDI 保持原有输出。音视频能否分层取决于服务生成的 MIDI。
- 加 `--preview` 查看分声部简谱，加 `--png --png-mode numbers` 导出上方旋律、下方和弦的数字谱。键位谱仍在一格中显示同时按下的键。

```bash
python -m m2s_skill song.mid --preview --png --png-mode numbers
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
音频 (mp3 / wav)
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

MIDI 转换由 `muscriptor2sky>=2.2.1,<3` 提供，包含 tempo 变化处理、同音高重叠音符配对，以及面向 15 键的旋律与和声优化。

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

**从 [PyPI](https://pypi.org/project/muscriptor2sky-skill/) 安装或升级命令行工具**

在 Python 虚拟环境里运行以下命令可安装 PyPI 上已发布的版本。双图功能需要 2.2.1 或更新版本。

```bash
python -m pip install -U muscriptor2sky-skill
python -m m2s_skill --version
```

**在支持 Agent Skills 的客户端中安装**

[下载 Skill 包](https://github.com/eeesssr/muscriptor2sky/releases/download/desktop-v2.2.1/muscriptor2sky-skill-2.2.1.zip)，解压后将 `muscriptor2sky-skill/` 整个目录放进客户端的 skills 目录。在客户端的 Python 环境中进入该目录。带有 `bundled/` 的发行包可先运行 `python -m pip install --find-links ./bundled "muscriptor2sky==2.2.1" "muscriptor2sky-skill==2.2.1"`。pip 会选择本机对应的 Rust 扩展。只有源码时，先安装同版本的核心 wheel，或在主仓库通过 Rust 构建核心，再执行以下命令。

```bash
python -m pip install .
python -m m2s_skill --check
```

本地 MIDI 可离线转换，不依赖转谱服务。音频和视频流程会把音频发送给第三方 MuScriptor 服务。全量环境检查包括网络连通性，服务不可用时仍可使用本地 MIDI。

### 运行依赖

Skill 运行时会使用以下组件：

| 包 | 作用 |
|---|---|
| `muscriptor2sky` | MIDI → 光遇琴谱，以及琴谱 → 图片 |
| `yt-dlp` | 从视频链接下载 |
| `imageio-ffmpeg` | 音频转码，**自带静态 ffmpeg 二进制** |
| `Pillow` | 图片导出（`--png`） |

`imageio-ffmpeg` 自带 ffmpeg 可执行文件，不需要单独安装系统级 ffmpeg。MP3 和 WAV 直接上传，其他格式先转成单声道 MP3。上传时每次读取 128 KiB，并保留完整的请求长度。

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
| `--grid` | 量化网格（拍），默认 0.25。0 保留原始毫秒时间，可能出现网格兼容提示 |
| `--root` | 最低键 MIDI 音高，默认 60，范围 0–103 |
| `--transpose` | 自动移调 `auto`（默认）或保持原调 `none` |
| `--bpm` | 强制恒速，默认保留 MIDI 速度变化 |
| `--virtual-notes` | 实验性虚音，只在复音名额充足时添加 |
| `--piano-only` | 只保留钢琴轨 |
| `--preview` | 额外打印简谱预览（**默认不打印**） |
| `--force` | 允许替换已有输出，默认关闭 |
| `--png` | 额外导出键位谱图片（**默认不导出**） |
| `--png-mode` | `keys` 格子谱（默认）/ `numbers` 简谱 / `both` 格子谱+简谱 |
| `--png-light` | 图片白底，适合打印 |
| `--png-max-rows` | 默认 0，每首一张长图。设为正整数可指定每张行数 |
| `--quiet` | 只输出结果路径 |
| `--check` | 检查核心版本、转谱服务、下载和转码环境 |
| `--version` | 打印 Skill 版本 |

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

用 `python -m m2s_skill song.mid --png --png-mode both` 可一次输出 `song.txt`、`song_格子谱.png` 和 `song_简谱.png`。单独导出时也会加对应的图片后缀。分页时按谱种分别编号。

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

想要简谱就用 `--png-mode numbers`。两种谱都默认每行最多 8 格，每首一张竖向 PNG。要分张时可加 `--png-max-rows 8`。

## 作为 AI skill 使用

仓库根目录的 [`SKILL.md`](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/SKILL.md) 是给 AI Agent 读的说明书，
包含什么时候该用它、怎么调用、出错怎么办。

把完整仓库放进客户端的 skills 目录。用户要求把链接或文件转为光遇琴谱时，Agent 可以按说明调用。

## 平台支持情况

以下是项目早期的平台测试记录（2026-12）。耗时受网络和转谱服务负载影响。

| 平台 | 链接可解析 | 纯音频流 | 需要 ffmpeg | 实测结果 |
|---|---|---|---|---|
| B站 | ✓ | ✓ 有 m4a | 需要（转 mp3） | 跑通，64 秒 |
| 小红书 | ✓ | ✗ 只有 mp4 | 需要（抽音轨+转码） | 跑通，56 秒 |
| YouTube | ✓ | ✓ | 需要（转 mp3） | 同上 |
| 抖音 | 视情况 | ✗ 多数只有 mp4 | 需要 | 同小红书 |

同一首歌（《愿与愁》）用 B站和小红书两个链接分别跑，
两次生成的简谱开头相似。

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
已生成光遇琴谱：/path/to/DJ OKAWARI - Flower Dance.txt

源音符 2584 → 输出音符 2242
移调 +1 半音
起始 80.48 BPM（变速）    速度范围 76.36–106.17 BPM
映射：精确 1348 / 八度折叠 846 / 半音吸附 48 / 同键合并 342 / 超复音丢弃 0
旋律可弹性 97.7%
时间网格 25 ms，间隔校验通过
主旋律保留 1314/1314（100.0%）
定调 pitchLevel = 0（C 调，游戏默认，直接能弹）
格式自检：UTF-16LE(BOM) | 音符 2242 | 最大复音 6 | 时长 261.9s
```

生成的 `.txt` 是 SkyStudio 谱面规范（UTF-16LE + BOM），
可以直接导入 SkyStudio 或各种光遇自动弹琴工具。
加了 `--png` 的话还会多出一组键位谱图片，照着图片就能弹。

以上数据来自核心仓库的 [Flower Dance 示例](https://github.com/eeesssr/muscriptor2sky/tree/main/examples/flower-dance)。变速曲显示起始 BPM 和速度范围。使用 `--bpm` 时显示指定的恒速。TXT 中的 `bpm` 用于计时，例如 2400 表示每格 25 ms，原曲的一拍可以占多个格。旋律可弹性表示移调后不需要半音吸附的旋律音占比，主旋律保留率统计实际写出的旋律音。

PNG 图头与报告显示 MIDI 演奏速度，TXT 的 `bpm` 仅用于时间网格。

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

## 更新日志

### v2.2.1（2026-12-28）

- 支持 `--png-mode both` 同时导出两种谱。生成的 PNG 带 `_格子谱` 或 `_简谱` 后缀。

### v2.2.0（2026-12-25）

- 转换核心最低版本提升至 2.2.0。转换前检查版本，避免旧内核将双轨 MIDI 合并为单层。
- 自动保留旋律轨与和弦轨，报告和简谱预览分别显示两个声部，数字谱分行对齐。

### v2.1.0（2026-12-21）

- 报告显示 MIDI 演奏速度、变速范围或指定的恒速，原有 TXT 计时数据保持不变。与 2.1.0 核心搭配时，PNG 标题栏也显示演奏速度。
- 兼容 2.0.2 核心。旧版绘图模块下隐藏含错误速度的标题栏，仍可在转换报告中查看速度。

### v2.0.2（2026-12-20）

- 使用 2.0.2 及以上的 2.x 内核，保留声部并校验时间和全部曲目。
- 默认保护已有输出，按需使用 `--force`。明确请求导图时，图片失败会返回错误并保留 TXT。

### v2.0.1（2026-12-20）

- 本地 MIDI 和音视频转谱结果统一调用 `muscriptor2sky.convert_file`，与桌面、网页、Python 命令行共用 Rust 内核。
- 下载或上传音频前检查原生扩展及版本，缺少扩展时提示安装。保留本地离线、预览和 PNG 导出选项。

### v1.7.1（2026-12-20）

- 依赖 Python 核心 `muscriptor2sky>=1.7.1`，分段绘制长图，数字谱保留同一时刻的全部键位。

- 命令行与 Python 入口的图片导出统一为每行 8 格、每首一张竖向长图。使用 `--png-max-rows 8` 可恢复每张 8 行的分页方式。

### v1.7.0（2026-12-19）

- 版本号与核心同步到 1.7.0。下载或转谱前检查核心版本，发现旧版时给出 GitHub 安装命令。
- 跟随新版时间网格、旋律吸附、同键合并与复音分配。新增 `--root`、`--transpose`、`--bpm`、`--virtual-notes` 和 `--version`。
- 报告区分谱面 BPM、旋律可弹性和主旋律保留率，网格有兼容风险时单独提示。回读校验失败会明确报错。
- 本地 MIDI 跳过网络和临时音频目录。默认仍只输出 txt，按需预览、逐页保存 PNG。
- 让 yt-dlp 一次完成格式选择和下载，按实际返回的文件路径读取。MP3 和 WAV 跳过转码。上传音频分块读取，服务繁忙时从头重试。
- 参数错误在下载前报告。命令行退出时清理临时音频与 MIDI。曲名中的文件名特殊字符只影响保存路径，保留谱内标题。
- 增加本地 MIDI、下载路径、音频上传与重试、临时目录清理、虚音上限和旧版核心检查的离线回归测试。

## 开发测试

```bash
python -m pip install pytest
python -m pytest -q
```

先按上文安装依赖。默认不向外部服务发送音频。需要验证实时转谱时，可用 `python -m pytest tests/test_live.py --run-live` 发送测试生成的合成音频。

## 相关

- [muscriptor2sky](https://github.com/eeesssr/muscriptor2sky) — 转换核心，MIDI → 琴谱 → 图片
- [muscriptor2sky 网页版](https://eeesssr.github.io/muscriptor2sky/) — 浏览器里直接转，也能导出键位谱图片
- [MuScriptor](https://muscriptor.kyutai.org/) — 音频转 MIDI 服务（Kyutai）
- [SkyStudio](https://play.google.com/store/apps/details?id=com.Maple.SkyStudio) — 光遇琴谱编辑器标准

## 许可

[MIT](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/LICENSE)

本项目只做格式转换，不附带任何乐谱。转谱他人作品请自行确认授权。
本项目为独立第三方工具，与 Kyutai 无关联，未获其背书。
