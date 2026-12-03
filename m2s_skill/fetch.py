# -*- coding: utf-8 -*-
"""
音视频下载
==========

把「用户丢过来的链接」变成「一个能喂给转谱服务的音频文件」。

核心策略：尽量不下 ffmpeg 的依赖
---------------------------------
视频平台通常提供两种流：

  · 纯音频流（m4a / webm-opus）：B站、YouTube 都有。下载下来就能直接上传，
    **不需要 ffmpeg**。
  · 只有视频流（mp4）：小红书、抖音常见。必须抽音轨，**需要 ffmpeg**。

所以这里的顺序是：

  1. 先问 yt-dlp 有没有纯音频格式 -> 有就直接下，全程不碰 ffmpeg
  2. 没有纯音频 -> 下视频，再让 ffmpeg 抽（此时 ffmpeg 是硬需求）
  3. 连 yt-dlp 都没有 -> 明确告诉用户装什么，而不是假装能下
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

from . import ffmpeg as FF


class DownloadError(RuntimeError):
    """下载或转码失败，message 是给用户看的中文说明。"""


def _ytdlp_cmd():
    """返回可用的 yt-dlp 调用方式，没有则 None。"""
    if shutil.which('yt-dlp'):
        return ['yt-dlp']
    try:
        import yt_dlp  # noqa: F401
        return [sys.executable, '-m', 'yt_dlp']
    except Exception:
        return None


def have_ytdlp():
    return _ytdlp_cmd() is not None


def _run(cmd, timeout=1800):
    """跑子进程，返回 (ok, 输出)。"""
    try:
        p = subprocess.run(
            cmd, capture_output=True, timeout=timeout,
            encoding='utf-8', errors='replace',
        )
        return p.returncode == 0, (p.stdout or '') + (p.stderr or '')
    except FileNotFoundError:
        return False, '找不到命令: %s' % cmd[0]
    except subprocess.TimeoutExpired:
        return False, '命令超时'
    except Exception as e:
        return False, str(e)


def probe(url):
    """探测链接信息，不下载。返回 dict（title/duration/formats）。

    失败返回 None —— 探测失败不代表不能下，只是拿不到元数据。
    """
    cmd = _ytdlp_cmd()
    if cmd is None:
        return None
    ok, out = _run(list(cmd) + ['--no-warnings', '--no-playlist',
                                '--dump-json', url], timeout=120)
    if not ok:
        return None
    # 可能有多行（playlist），取第一行有效 JSON
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith('{'):
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None


def _has_audio_only(info):
    """判断探测结果里有没有「纯音频流」。"""
    if not info:
        return False
    for f in info.get('formats') or []:
        if f.get('vcodec') == 'none' and f.get('acodec') not in (None, 'none'):
            return True
    return False


def download_audio(url, out_dir, on_log=None):
    """下载链接里的音频，返回本地文件路径。

    优先只下音频流（不需要 ffmpeg）；实在没有纯音频流才下视频再抽。
    """
    os.makedirs(out_dir, exist_ok=True)
    cmd = _ytdlp_cmd()
    if cmd is None:
        raise DownloadError(
            "没有找到 yt-dlp，无法直接从链接下载。\n\n"
            "装一下就好：\n"
            "  pip install yt-dlp\n\n"
            "或者你自己把视频里的音频导成 mp3，把文件发给我。"
        )

    info = probe(url)
    audio_only = _has_audio_only(info)

    out_tpl = os.path.join(out_dir, '%(title).80s.%(ext)s')

    if audio_only:
        # 路径 A：只下音频流，全程不需要 ffmpeg
        base = list(cmd) + [
            '--no-playlist', '--no-warnings',
            '--format', 'bestaudio/best',
            '--output', out_tpl,
            url,
        ]
    else:
        # 路径 B：没有纯音频流，下视频，稍后抽音轨
        base = list(cmd) + [
            '--no-playlist', '--no-warnings',
            '--format', 'bestvideo+bestaudio/best',
            '--output', out_tpl,
            url,
        ]

    ok, log = _run(base)
    if on_log:
        on_log(log[-2000:] if log else '')
    if not ok:
        raise DownloadError(_explain_download_failure(log))

    files = _recent_media(out_dir)
    if not files:
        raise DownloadError('下载完成但没找到媒体文件，可能是链接不是视频页面')
    return files[0]


def _recent_media(d):
    """目录里最近下载的媒体文件。"""
    exts = ('.m4a', '.mp3', '.wav', '.webm', '.opus', '.flac', '.aac',
            '.mp4', '.mkv', '.mov')
    files = [os.path.join(d, f) for f in os.listdir(d)
             if os.path.splitext(f)[1].lower() in exts]
    files.sort(key=os.path.getmtime, reverse=True)
    return files


def prepare_audio(url_or_path, out_dir, on_log=None, on_note=None):
    """统一入口：链接或本地文件 -> 可直接上传的音频路径。

    返回值是「能直接喂给转谱服务」的文件。可能是 m4a，也可能是 mp3 ——
    转谱服务本身能处理多种容器，所以不强求转成 mp3。
    """
    src = (url_or_path or '').strip()

    if looks_like_url(src):
        media = download_audio(src, out_dir, on_log=on_log)
    else:
        media = ensure_audio_file(src)

    ext = os.path.splitext(media)[1].lower()

    # 实测：转谱服务能稳定解码的只有 mp3 / wav。
    # B站下载的是 m4a，直接上传会报 "Format not recognised"，
    # 所以这里统一转成 mp3，而不是「看起来是音频就直接传」。
    if ext == '.mp3':
        return media

    if not FF.have_ffmpeg():
        raise DownloadError(
            "需要 ffmpeg 把音频转成 mp3（转谱服务只稳定支持 mp3/wav）。\n\n"
            "最省事的装法：\n"
            "  pip install imageio-ffmpeg\n"
            "\n"
            "它会自带一个静态 ffmpeg 二进制，不用系统安装、不用管理员权限。\n"
            "\n"
            "或者用系统包管理器：\n" + FF.install_hint()
        )

    if on_note:
        on_note("正在把音频转成 mp3…")
    dst = os.path.join(out_dir, os.path.splitext(os.path.basename(media))[0] + '.mp3')
    ok, log = FF.extract_audio(media, dst)
    if not ok:
        raise DownloadError("音频转码失败。\n\nffmpeg 输出：\n" + (log or "")[-800:])
    return dst


def _explain_download_failure(log):
    """把 yt-dlp 的英文报错翻译成中文建议。"""
    low = (log or '').lower()
    if 'ffmpeg' in low:
        return (
            "下载到了视频，但需要 ffmpeg 才能合并/提取音频。\n\n"
            "安装方法：\n" + FF.install_hint()
        )
    if 'unsupported url' in low or 'is not a valid url' in low:
        return "这个链接 yt-dlp 不认识。确认一下是不是视频页面链接。"
    if 'private' in low or 'login' in low or 'sign in' in low:
        return (
            "这个视频需要登录才能看，下载不了。\n"
            "你可以自己在浏览器里把音频录下来，把 mp3 发给我。"
        )
    if 'not available' in low or 'unavailable' in low:
        return "这个视频在所在地区不可用，或者已被删除。"
    tail = '\n'.join((log or '').strip().splitlines()[-6:])
    return (
        "下载失败。\n\n原始报错：\n" + tail + "\n\n"
        "如果反复失败，可以自己把视频的音频导成 mp3 发给我。"
    )


def ensure_audio_file(path):
    """校验本地文件是不是可用的音频/视频。"""
    if not os.path.isfile(path):
        raise DownloadError("找不到文件：%s" % path)
    ext = os.path.splitext(path)[1].lower()
    ok = ('.mp3', '.wav', '.flac', '.m4a', '.aac', '.ogg', '.opus', '.wma',
          '.mp4', '.mkv', '.mov', '.webm')
    if ext not in ok:
        raise DownloadError(
            "这个文件看起来不是音频或视频（" + ext + "）。\n"
            "支持：mp3 / wav / flac / m4a / aac / ogg / opus / mp4 / mkv / mov"
        )
    return os.path.abspath(path)


def looks_like_url(s):
    """判断输入是链接还是本地文件路径。"""
    return bool(re.match(r'^https?://', (s or '').strip(), re.I))
