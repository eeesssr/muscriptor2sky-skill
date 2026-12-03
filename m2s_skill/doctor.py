# -*- coding: utf-8 -*-
"""
环境自检
========

把整条链路上可能缺的东西一次查清，并且**分清哪些是硬需求、哪些是可绕过**。

这一点很重要：早期版本把 ffmpeg 当硬性前置条件，结果 B站这种有纯音频流的
平台明明不需要它，用户却被挡在门外。现在按实际情况分级：

  硬需求：Python、muscriptor2sky、网络
  建议有：yt-dlp（没有就只能转本地文件）
  按需有：ffmpeg（转谱服务只吃 mp3/wav，所以基本都需要）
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

    # muscriptor2sky
    try:
        from .pipeline import _find_muscriptor2sky
        found = _find_muscriptor2sky()
    except Exception:
        found = False

    if found:
        try:
            import muscriptor2sky
            ver = getattr(muscriptor2sky, '__version__', '?')
            lines.append(_line('muscriptor2sky', True, '版本 ' + str(ver)))
        except Exception:
            lines.append(_line('muscriptor2sky', True, '已找到'))
    else:
        lines.append(_line('muscriptor2sky', False, 'pip install muscriptor2sky'))
        hard_ok = False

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
