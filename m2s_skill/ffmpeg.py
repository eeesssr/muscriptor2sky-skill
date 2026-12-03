# -*- coding: utf-8 -*-
"""
ffmpeg 探测与按需使用
====================

为什么单独一个模块
------------------
ffmpeg 是这条链路里唯一一个「体积大、不能打包进仓库、但某些路径又必须要」
的依赖。所以不能简单地「有就用、没有就算」，得按场景区分：

  · B站 等平台：有纯音频流（m4a），直接下载即可，**完全不需要 ffmpeg**
  · 小红书、抖音 等：只给视频流（mp4），必须用 ffmpeg 抽出音轨
  · 本地音频文件：多数格式可直接上传，只有少数编码需要转码

所以这里的策略是：
  1. 优先找 PATH 里的 ffmpeg
  2. 找不到就找常见安装位置（winget/brew/apt 装完可能没进 PATH）
  3. 再找不到，看有没有 imageio-ffmpeg（pip 装的轻量包，自带二进制）
  4. 都没有，返回 None，由调用方决定是「绕过去」还是「告诉用户装」

绝不自动下载二进制 —— 那是用户机器，不该被脚本偷偷塞东西。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys


_cached = None
_searched = False


def _candidate_paths():
    """常见安装位置。装完没进 PATH 是常态。"""
    out = []
    if sys.platform.startswith('win'):
        local = os.environ.get('LOCALAPPDATA', '')
        prog = os.environ.get('ProgramFiles', '')
        out += [
            os.path.join(local, 'Microsoft', 'WinGet', 'Packages'),
            os.path.join(prog, 'ffmpeg', 'bin', 'ffmpeg.exe'),
            r'C:\ffmpeg\bin\ffmpeg.exe',
            r'C:\ProgramData\chocolatey\bin\ffmpeg.exe',
        ]
    else:
        out += [
            '/usr/bin/ffmpeg',
            '/usr/local/bin/ffmpeg',
            '/opt/homebrew/bin/ffmpeg',
        ]
    return out


def _find_in_dirs(root, name='ffmpeg.exe', depth=4):
    """在目录树里浅层搜索。winget 的包目录层级很深，只搜 4 层。"""
    root = os.path.abspath(root)
    base_depth = root.rstrip(os.sep).count(os.sep)
    try:
        for cur, dirs, files in os.walk(root):
            if cur.rstrip(os.sep).count(os.sep) - base_depth > depth:
                dirs[:] = []
                continue
            if name in files:
                return os.path.join(cur, name)
    except (PermissionError, OSError):
        pass
    return None


def find_ffmpeg():
    """返回 ffmpeg 可执行文件路径，找不到返回 None。

    结果会缓存，避免每次调用都扫盘。
    """
    global _cached, _searched
    if _searched:
        return _cached
    _searched = True

    # 1. PATH
    p = shutil.which('ffmpeg')
    if p:
        _cached = p
        return p

    # 2. 常见位置
    for cand in _candidate_paths():
        if not cand:
            continue
        if os.path.isfile(cand):
            _cached = cand
            return cand
        if os.path.isdir(cand):
            hit = _find_in_dirs(cand)
            if hit:
                _cached = hit
                return hit

    # 3. imageio-ffmpeg（pip 包，自带二进制）
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.isfile(p):
            _cached = p
            return p
    except Exception:
        pass

    _cached = None
    return None


def have_ffmpeg():
    """是否可用。"""
    return find_ffmpeg() is not None


def run(args, timeout=1800):
    """用找到的 ffmpeg 跑一条命令。返回 (ok, 输出)。"""
    exe = find_ffmpeg()
    if not exe:
        return False, '没有 ffmpeg'
    try:
        p = subprocess.run(
            [exe] + list(args),
            capture_output=True, timeout=timeout,
            encoding='utf-8', errors='replace',
        )
        return p.returncode == 0, (p.stdout or '') + (p.stderr or '')
    except subprocess.TimeoutExpired:
        return False, 'ffmpeg 超时'
    except Exception as e:
        return False, str(e)


def extract_audio(video_path, out_path, sample_rate=22050):
    """从视频里抽音频，输出单声道 mp3。

    单声道 + 22kHz 是为了减小上传体积 —— 转谱模型对音质要求不高，
    但体积小能显著加快上传和推理。
    """
    ok, log = run([
        '-y', '-i', video_path,
        '-vn', '-ac', '1', '-ar', str(sample_rate),
        '-b:a', '128k', out_path,
    ])
    return ok, log


def to_mp3(src, dst, sample_rate=22050):
    """任意音频 -> mp3。"""
    ok, log = run([
        '-y', '-i', src,
        '-vn', '-ac', '1', '-ar', str(sample_rate),
        '-b:a', '128k', dst,
    ])
    return ok, log


def install_hint():
    """给用户的安装指引（按平台）。"""
    if sys.platform.startswith('win'):
        return (
            "  winget install Gyan.FFmpeg\n"
            "  或下载 https://www.gyan.dev/ffmpeg/builds/ 解压后把 bin 目录加进 PATH"
        )
    if sys.platform == 'darwin':
        return "  brew install ffmpeg"
    return "  sudo apt install ffmpeg      # Debian/Ubuntu\n  sudo dnf install ffmpeg      # Fedora"
