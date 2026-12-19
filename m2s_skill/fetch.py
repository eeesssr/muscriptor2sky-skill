# -*- coding: utf-8 -*-
"""音视频准备。由 yt-dlp 一次选出纯音频或带声音的视频，再按需转成 MP3。"""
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


def download_audio(url, out_dir, on_log=None):
    """下载链接里的音频，返回本地文件路径。

    让 yt-dlp 优先选纯音频流，找不到时再下载带声音的视频。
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

    # 把选择交给同一个 yt-dlp 进程，省掉一次独立的 --dump-json 和页面解析。
    # 使用最终文件名，复用工作目录时不能按修改时间猜测本次下载的文件。
    out_tpl = os.path.join(os.path.abspath(out_dir), '%(title).80s.%(ext)s')
    ok, log = _run(list(cmd) + [
        '--no-playlist', '--no-warnings', '--no-simulate',
        '--format', 'bestaudio/best', '--output', out_tpl,
        '--print', 'after_move:%(filepath)j', url,
    ])
    if on_log:
        on_log(log[-2000:] if log else '')
    if not ok:
        raise DownloadError(_explain_download_failure(log))

    for line in log.splitlines():
        if not line.startswith('"'):
            continue
        try:
            path = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(path, str) and os.path.isfile(path):
            return path
    raise DownloadError('下载完成但没有收到有效文件路径，请检查链接或升级 yt-dlp。')


def prepare_audio(url_or_path, out_dir, on_log=None, on_note=None):
    """统一入口：链接或本地文件 -> 可直接上传的音频路径。

    MP3 与 WAV 可直接送给转谱服务，其余格式提取为单声道 MP3。
    """
    src = (url_or_path or '').strip()

    if looks_like_url(src):
        media = download_audio(src, out_dir, on_log=on_log)
    else:
        media = ensure_audio_file(src)

    ext = os.path.splitext(media)[1].lower()

    if ext in ('.mp3', '.wav'):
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
