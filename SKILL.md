---
name: muscriptor2sky-skill
description: 用户明确想把 MIDI、音频、本地视频或视频链接转成光遇 15 键 SkyStudio 琴谱时使用。支持生成 txt、按需预览简谱或导出键位谱与数字谱 PNG。
metadata:
  version: "2.2.1"
---

# muscriptor2sky-skill

## 选择输入与输出

- 本地 `.mid` 或 `.midi` 直接离线转谱。保留原始轨道和轨名，将文件直接传给转换器。
- 识别到旋律轨和和弦轨时，TXT 自动使用 `1Key` 和 `2Key`，数字谱分行显示。单轨或分工不明确时沿用单层，勿按高低音强拆。音视频转谱能否分层取决于服务返回的 MIDI。
- 音频和视频会被提取为音频并提交给第三方 MuScriptor 服务。使用前说明数据去向，遵循用户的分享权限。只收到链接且意图不明时，先确认用途。
- 默认使用游戏乐器 C 调，仅在用户指定时调整定调。多人声或伴奏密集时，若用户只想要钢琴部分，可用 `--piano-only`。
- 已有同名输出时可选择其他文件名或目录。确认需要替换旧结果时使用 `--force`。请求 PNG 后若导出失败，请说明已生成的 TXT 和图片错误。
- 默认交付一个 UTF-16LE 带 BOM 的 `.txt`。只有用户要求时才添加预览或 PNG。未指定曲名时用原文件名或已知标题。

## 安装与检查

在含本文件的仓库根目录、目标 Python 环境中运行。保留完整的 `m2s_skill/` 目录。

有 `bundled/` 时执行以下命令。pip 会选择当前平台的 Rust 扩展，其余依赖按需从包索引安装。

```bash
python -m pip install --find-links ./bundled "muscriptor2sky==2.2.1" "muscriptor2sky-skill==2.2.1"
```

只有源码时执行 `python -m pip install .`。核心依赖为 `muscriptor2sky>=2.2.1,<3`。缺少对应平台 wheel 时，需要 Rust 和本地编译器，先在核心仓库运行 `python -m pip install -e .`。安装后运行 `python -m m2s_skill --version` 和 `python -c "import muscriptor2sky as m; print(m.CORE_VERSION)"` 检查版本。

本地 MIDI 和转谱服务返回的 MIDI 都调用同一 Rust 内核。加载失败时先修复依赖，避免上传后才发现无法转换。需要诊断在线服务时执行 `python -m m2s_skill --check`。网络检查失败不影响本地 MIDI。

## 执行

```bash
python -m m2s_skill "<链接或文件路径>" -o "<输出目录>" -n "曲名"
```

| 用户需求 | 参数 |
|---|---|
| 作者与转谱者署名 | `-a "作者"` 和 `--transcribed "转谱者"` |
| 音频只转钢琴轨 | `--piano-only`，不作用于已有 MIDI |
| 主旋律或简化和弦 | `--max-poly 1` 只留一键，2 或 3 限制同时按键数，默认 0 不限 |
| 更细的节奏 | `--grid 0.125`。默认 0.25 拍，0 保留原始毫秒时间，可能有网格兼容提示 |
| 保留原调或指定音域 | `--transpose none` 或 `--root 57`，默认自动移调、最低键 60 |
| 强制恒速 | `--bpm 120`，省略时跟随 MIDI 变速 |
| 指定游戏乐器定调 | `--pitch-level 0` 到 `11`，默认 0，仅写入元数据 |
| 实验性虚音 | `--virtual-notes`，名额不足时跳过整组 |
| 预览简谱 | `--preview` |
| 分享或打印 | `--png` 生成 `曲名_格子谱.png`，`--png --png-mode numbers` 生成 `曲名_简谱.png`，`--png --png-mode both` 同时生成两种图片。白底加 `--png-light`，每行最多 8 格，每首默认一张竖向长图。仅在明确要求分页时添加 `--png-max-rows 8` |
| 仅输出文件路径 | `--quiet` |

## 交付与排错

确认生成的文件路径，说明输出音符数、主旋律保留率和自检结果。报告中出现双声部时，可分别列出旋律与和弦音数。需要说明速度时，使用报告里的 MIDI 速度、变速曲的起始 BPM 和范围，或用户指定的强制恒速。TXT 的 `bpm` 和 `info["bpm"]` 是计时刻度，不能当作原曲速度。若有网格风险，保留提示，并说明可尝试默认的 `--grid 0.25`。图片被跳过时交付已生成的琴谱并说明原因。

需要登录或付费的视频可改用用户有权提供的本地音频或 MIDI。服务限流时说明失败阶段，避免反复提交。音频转谱较慢时报告当前进度。
