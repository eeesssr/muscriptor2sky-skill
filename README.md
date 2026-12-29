# muscriptor2sky-skill

[下载正式版 2.2.2](https://github.com/eeesssr/muscriptor2sky/releases/download/desktop-v2.2.2/muscriptor2sky-skill-2.2.2.zip) · [更新日志](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/CHANGELOG.md) · [Agent 使用说明](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/SKILL.md) · [转换核心](https://github.com/eeesssr/muscriptor2sky) · [网页版](https://eeesssr.github.io/muscriptor2sky/)

[![PyPI](https://img.shields.io/pypi/v/muscriptor2sky-skill?label=PyPI&logo=pypi&logoColor=white&style=flat&cacheSeconds=300&release=222)](https://pypi.org/project/muscriptor2sky-skill/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/LICENSE)

将 MIDI、音频、视频或链接转成光遇 15 键 SkyStudio 琴谱。

| 输入 | 处理方式 |
|---|---|
| 本地 MIDI | 本机生成 TXT，可同时导出格子谱和简谱 |
| 本地 TXT | 本机将第一首还原为 `曲名-restored.mid` |
| 音频、视频或链接 | 提取音频后发送给第三方 [MuScriptor](https://muscriptor.kyutai.org/) 转谱，请先确认分享权限 |

## 安装

安装 PyPI 正式版后即可转谱。

```bash
python -m pip install -U muscriptor2sky-skill
python -m m2s_skill song.mid --png --png-mode both
```

使用 Agent 时，把完整的 `muscriptor2sky-skill/` 放到客户端的 skills 目录，按 [SKILL.md](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/SKILL.md) 在该客户端的 Python 环境中安装依赖。

也可以直接告诉 Agent「帮我安装这个 Skill https://github.com/eeesssr/muscriptor2sky-skill 」。

## 常用命令

```bash
python -m m2s_skill song.mid -o output --max-poly 3 --preview
python -m m2s_skill song.mp3 --piano-only --png --png-mode numbers
python -m m2s_skill song.mid --offline --low-drift
python -m m2s_skill song.txt --offline --note-ms 120
python -m m2s_skill --check-updates
```

| 需求 | 参数 |
|---|---|
| 选目录、改名 | `-o output -n "曲名"`。同名文件默认受保护，确认替换后用 `--force` |
| 旋律与和弦 | 建议将 MIDI 轨命名为 `Melody` 和 `Chords`，简谱会分行显示 |
| 控制复音 | `--max-poly 1` 每次只按一键，优先旋律。只有伴奏时仍会保留一键 |
| 节奏 | 默认 `--grid 0.25`。`--grid 0` 保留毫秒起音。长曲逐渐错拍时可试 `--low-drift`，网格为 0 时无效 |
| 音域与移调 | `--root 60`、`--transpose none`、`--pitch-level 0`。`--bpm 120` 可强制恒速 |
| 图片 | `--png --png-mode both` 同时导出两种谱，`--png-max-rows 8` 分页，`--png-light` 白底 |
| 还原音长 | `--note-ms 120` 指定毫秒，`--note-len 0.25` 指定谱面拍。两者互斥，默认自动 |
| 查看选项 | `python -m m2s_skill --help`。`--check` 会联网诊断转谱服务 |

自动音长取 0.25 谱面拍与 100 毫秒中的较大值。自动和毫秒模式会在同声部同键重奏时提前收音。TXT 的 BPM 代表时间网格，无法还原原始演奏速度和拍号。需要保留拍号时请从 MIDI 直接导图。

## 每次运行前检查版本

处理输入前，程序会查询 PyPI 上的 Skill 和兼容的核心正式版，只发送固定包名。发现更新会暂停并返回 `3`，Agent 先询问用户。用户同意后更新并复查实际加载的版本。选择本次不更新时，原命令加 `--keep-current`，下次仍检查。不会自动安装或降级。

检查失败会提示，本地 MIDI 和 TXT 可继续处理。用户明确要求完全离线时可用 `--offline`。单独执行 `--check-updates` 返回 `0` 表示无需更新，`1` 表示检查不完整且没有已知更新，`3` 表示有更新。

Python 调用遇到更新会抛出 `m2s_skill.updates.UpdateAvailable`。仅在用户选择保留当前版本时，用 `with m2s_skill.updates.checked_run(keep_current=True):` 包裹本次重试。

## 测试与许可

安装开发依赖后运行 `python -m pytest -q`。默认离线，显式加 `--run-live` 才会向转谱服务发送合成测试音频。

[MIT 许可](https://github.com/eeesssr/muscriptor2sky-skill/blob/main/LICENSE) · 独立第三方项目，与 Mirelo / Kyutai 无隶属关系。
