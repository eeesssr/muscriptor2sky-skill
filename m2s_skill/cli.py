# -*- coding: utf-8 -*-
"""命令行入口：muscriptor2sky-skill"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import sys
import tempfile

from . import __version__, pipeline, updates


def build_parser():
    ap = argparse.ArgumentParser(
        prog='muscriptor2sky-skill',
        description='把视频链接 / 音频文件直接变成光遇 15 键琴谱（一条龙）',
        epilog='示例: muscriptor2sky-skill https://www.bilibili.com/video/BVxxxx',
    )
    ap.add_argument("--version", action="version", version="%(prog)s " + __version__)
    ap.add_argument("source", nargs="?", default=None,
                    help="视频链接、音频文件、本地 MIDI 或 SkyStudio TXT")
    ap.add_argument("-o", "--out-dir", default=None, help="输出目录（默认当前目录）")
    ap.add_argument("-n", "--name", default=None, help="曲名（默认取文件名）")
    ap.add_argument("-a", "--author", default=None, help="作者")
    ap.add_argument("--transcribed", default=None,
                    help="转谱者署名（默认留空）")
    ap.add_argument("--pitch-level", type=int, default=0,
                    help="定调 0-11，默认 0=C 调（游戏默认，推荐）")
    ap.add_argument("--max-poly", type=int, default=0,
                    help="同时发音上限，0=不限")
    ap.add_argument("--low-drift", action="store_true", help="减少长曲累计漂移，grid=0 时无效")
    ap.add_argument("--grid", type=float, default=0.25,
                    help="量化网格（拍），默认 0.25，0 保留原始毫秒时间")
    ap.add_argument("--ppq", type=int, default=480, help="TXT 还原的 MIDI 分辨率，默认 480")
    duration = ap.add_mutually_exclusive_group()
    duration.add_argument("--note-ms", type=float, help="TXT 还原音长（毫秒），遇同键重奏截短")
    duration.add_argument("--note-len", type=float, help="TXT 还原音长（谱面拍），未指定时自动")
    ap.add_argument("--root", type=int, default=60, help="最低键 MIDI 音高，默认 60")
    ap.add_argument("--transpose", choices=("auto", "none"), default="auto",
                    help="auto 自动移调，none 保持原调")
    ap.add_argument("--bpm", type=float, default=None, help="强制恒速，默认跟随 MIDI 变速")
    ap.add_argument("--virtual-notes", action="store_true", help="启用实验性虚音，仍受复音上限约束")
    ap.add_argument("--piano-only", action="store_true",
                    help="只保留钢琴轨（转谱时过滤掉其它乐器）")
    ap.add_argument("--preview", action="store_true",
                    help="额外打印简谱预览（默认不打印，只在用户要看时才用）")
    ap.add_argument("--png", action="store_true",
                    help="额外导出图片（默认不导出，需 Pillow）")
    ap.add_argument("--png-mode", choices=("keys", "numbers", "both"), default="keys",
                    help="keys=格子谱（默认）| numbers=简谱 | both=格子谱+简谱")
    ap.add_argument("--png-light", action="store_true",
                    help="图片用白底（适合打印）")
    ap.add_argument("--png-max-rows", type=int, default=0,
                    help="默认每行 8 格，0 为整首长图；正整数指定每张行数")
    ap.add_argument("--force", action="store_true", help="允许覆盖已有的同名输出")
    ap.add_argument("--quiet", action="store_true", help="只输出结果路径")
    version = ap.add_mutually_exclusive_group()
    version.add_argument("--check-updates", action="store_true", help="只查询 Skill 与转换核心的正式版")
    version.add_argument("--keep-current", action="store_true", help="用户已选择本次使用当前版本，仍检查版本")
    version.add_argument("--offline", action="store_true", help="仅限本地 MIDI 或 TXT 完全离线运行，不查询 PyPI")
    version.add_argument("--check", action="store_true",
                    help="检查环境（转谱服务、yt-dlp、ffmpeg、muscriptor2sky）")
    return ap


def do_check():
    """自检：把这条链路上所有外部依赖都试一遍。"""
    from . import doctor
    ok, report = doctor.check()
    print(report)
    return 0 if ok else 1


def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.check_updates:
        try:
            return 0 if updates.check_updates(report=True) else 1
        except updates.UpdateAvailable as exc:
            print(exc, file=sys.stderr)
            return updates.UPDATE_PENDING
    if args.check:
        return do_check()

    if not args.source:
        build_parser().error("需要给一个视频链接、音频文件或 MIDI 文件（或用 --check 检查环境）")

    local = pipeline.is_local_midi(args.source.strip()) or pipeline.is_local_sheet(args.source.strip())
    if args.offline and not local:
        build_parser().error("--offline 只支持本地 .mid、.midi 或 .txt 文件")
    instruments = ['acoustic_piano'] if args.piano_only else None

    def on_step(msg):
        if not args.quiet:
            print('[进度] ' + msg, file=sys.stderr)

    def on_progress(done, total, msg):
        if not args.quiet:
            print('[转谱] ' + msg, file=sys.stderr)

    try:
        with updates.checked_run(keep_current=args.keep_current, offline=args.offline):
            # 本地 MIDI 和 TXT 不需要中间目录。中间音频和 MIDI 随工作目录清理，用户输入和输出留在原处。
            work = (nullcontext() if local
                    else tempfile.TemporaryDirectory(prefix='m2s-skill-'))
            with work as work_dir:
                r = pipeline.run(
                    args.source, work_dir=work_dir, force=args.force,
                    note_len=args.note_len, note_ms=args.note_ms, ppq=args.ppq,
                    out_dir=args.out_dir, name=args.name, author=args.author,
                    transcribed=args.transcribed, pitch_level=args.pitch_level,
                    max_poly=args.max_poly, grid=args.grid, low_drift=args.low_drift, root=args.root,
                    transpose=args.transpose, bpm=args.bpm, virtual_notes=args.virtual_notes,
                    instruments=instruments, on_step=on_step, on_progress=on_progress,
                    png=args.png, png_mode=args.png_mode, png_light=args.png_light,
                    png_max_rows=args.png_max_rows, preview=args.preview,
                )
    except updates.UpdateAvailable as exc:
        print(exc, file=sys.stderr)
        return updates.UPDATE_PENDING
    except (RuntimeError, OSError, ValueError) as e:
        print('错误: ' + str(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('已取消', file=sys.stderr)
        return 130

    if args.quiet:
        print(r['out'])
        for p in (r.get('png') or []):
            print(p)
        return 0

    print('')
    print(pipeline.format_report(r))

    # 简谱预览只有用户明确要（--preview）时才打印
    if args.preview:
        print('')
        print('-' * 50)
        print('简谱预览（前 20 行）')
        print('-' * 50)
        for line in (r.get('preview') or '').splitlines()[:20]:
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
