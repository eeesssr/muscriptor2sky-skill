# -*- coding: utf-8 -*-
"""muscriptor2sky-skill：把视频链接直接变成光遇 15 键琴谱。"""

# 注意：不要把 transcribe 函数直接导出成与子模块同名的名字，
# 否则 `from . import transcribe as T` 会拿到函数而不是模块。
from .pipeline import run, format_report, midi_to_sheet
from .transcribe import (
    transcribe as transcribe_audio,
    check_server,
    list_instruments,
    TranscribeError,
)
from .fetch import (
    prepare_audio,
    download_audio,
    ensure_audio_file,
    DownloadError,
    looks_like_url,
    have_ytdlp,
)
from .ffmpeg import find_ffmpeg, have_ffmpeg, install_hint

__version__ = '1.0.0'

__all__ = [
    'run', 'format_report', 'midi_to_sheet',
    'transcribe_audio', 'check_server', 'list_instruments', 'TranscribeError',
    'prepare_audio', 'download_audio', 'ensure_audio_file', 'DownloadError',
    'looks_like_url', 'have_ytdlp',
    'find_ffmpeg', 'have_ffmpeg', 'install_hint',
    '__version__',
]
