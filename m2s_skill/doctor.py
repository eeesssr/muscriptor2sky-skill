# -*- coding: utf-8 -*-
"""
环境自检
========

检查完整的链接转谱流程。离线 MIDI 只要求 Python 和转换核心。
"""
from __future__ import annotations

import sys

from . import ffmpeg as FF
from . import transcribe as T
from .fetch import have_ytdlp


def _line(name, ok, detail='', level='required'):
    """一行检查结果。level 决定符号。"""
    if ok:
        mark = '[OK]  '
    elif level == 'required':
        mark = '[缺少]'
    else:
        mark = '[建议]'
    return '  %s %s %s' % (mark, name.ljust(22), detail)


def check():
    """跑全部检查，返回 (是否可用, 报告文本)。"""
    lines = []
    hard_ok = True

    lines.append('环境检查')
    lines.append('-' * 58)

    # Python
    pv = '%d.%d.%d' % sys.version_info[:3]
    ok = sys.version_info >= (3, 8)
    lines.append(_line('Python', ok, pv))
    if not ok:
        hard_ok = False

    # 核心必须支持当前 Skill 的转换参数和时间网格。
    from .pipeline import _require_converter
    try:
        ver = _require_converter()
        lines.append(_line('muscriptor2sky', True, 'Rust 内核 ' + ver))
    except (RuntimeError, ImportError) as exc:
        lines.append(_line('muscriptor2sky', False, str(exc)))
        hard_ok = False

    local_ready = hard_ok

    # 转谱服务
    try:
        online = T.check_server()
    except Exception:
        online = False

    if online:
        try:
            n = len(T.list_instruments())
            lines.append(_line('转谱服务', True, '在线，支持 %d 种乐器' % n))
        except Exception:
            lines.append(_line('转谱服务', True, '在线'))
    else:
        lines.append(_line('转谱服务', False, '连不上 muscriptor.kyutai.org'))
        hard_ok = False

    # yt-dlp
    has_ytdlp = have_ytdlp()
    if has_ytdlp:
        lines.append(_line('yt-dlp', True, '已安装', level='suggest'))
    else:
        lines.append(_line('yt-dlp', False,
                           'pip install yt-dlp（否则只能转本地文件）',
                           level='suggest'))

    # ffmpeg
    fp = FF.find_ffmpeg()
    if fp:
        lines.append(_line('ffmpeg', True, fp))
    else:
        lines.append(_line('ffmpeg', False,
                           'pip install imageio-ffmpeg（最省事，自带二进制）',
                           level='suggest'))

    lines.append('-' * 58)

    if hard_ok:
        lines.append('核心依赖齐全，可以开始用。')
    elif local_ready:
        lines.append('转谱服务暂不可用。本地 MIDI 仍可离线转换。')
    else:
        lines.append('有必需项缺失，先补齐上面的 [缺少] 项。')

    if not has_ytdlp:
        lines.append('')
        lines.append('提示：没有 yt-dlp 时无法从链接直接下载，但可以传本地音频/视频文件。')

    if not fp:
        lines.append('')
        lines.append('提示：转谱服务只稳定支持 mp3/wav，没有 ffmpeg 时')
        lines.append('      m4a/视频等格式无法转码，可能上传失败。')

    return hard_ok, '\n'.join(lines)
