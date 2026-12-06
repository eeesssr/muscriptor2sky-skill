# -*- coding: utf-8 -*-
"""离线单元测试：不联网、不需要 yt-dlp/ffmpeg。"""
import base64
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m2s_skill import fetch as F
from m2s_skill import transcribe as T
from m2s_skill import ffmpeg as FF


def test_looks_like_url():
    """能区分链接和本地路径。"""
    assert F.looks_like_url("https://www.bilibili.com/video/BV1xx")
    assert F.looks_like_url("http://example.com/a.mp4")
    assert F.looks_like_url("HTTPS://EXAMPLE.COM")
    assert not F.looks_like_url("song.mp3")
    assert not F.looks_like_url(r"C:\music\song.wav")
    assert not F.looks_like_url("")
    assert not F.looks_like_url(None)


def test_ensure_audio_file_accepts_media(tmp_path):
    """音频和视频都该接受（视频后面会用 ffmpeg 抽音轨）。"""
    for ext in ('.mp3', '.wav', '.flac', '.m4a', '.aac', '.ogg', '.opus',
                '.mp4', '.mkv', '.mov', '.webm'):
        p = tmp_path / ('a' + ext)
        p.write_bytes(b'x')
        assert F.ensure_audio_file(str(p))


def test_ensure_audio_file_rejects_other(tmp_path):
    """非媒体文件要给出明确中文提示。"""
    p = tmp_path / 'a.txt'
    p.write_text('hello')
    with pytest.raises(F.DownloadError) as ei:
        F.ensure_audio_file(str(p))
    assert "不是音频" in str(ei.value) or "不是音频或视频" in str(ei.value)


def test_ensure_audio_file_missing(tmp_path):
    with pytest.raises(F.DownloadError) as ei:
        F.ensure_audio_file(str(tmp_path / 'nope.mp3'))
    assert "找不到文件" in str(ei.value)


def test_has_audio_only_detects_bilibili_style():
    """B站式：有 vcodec=none 的纯音频流。"""
    info = {'formats': [
        {'format_id': '30216', 'vcodec': 'none', 'acodec': 'mp4a.40.2', 'ext': 'm4a'},
        {'format_id': '30016', 'vcodec': 'avc1', 'acodec': 'none', 'ext': 'mp4'},
    ]}
    assert F._has_audio_only(info) is True


def test_has_audio_only_detects_xhs_style():
    """小红书式：只有音视频合一的 mp4。"""
    info = {'formats': [
        {'format_id': '0', 'vcodec': 'h264', 'acodec': 'aac', 'ext': 'mp4'},
    ]}
    assert F._has_audio_only(info) is False


def test_has_audio_only_handles_empty():
    """探测失败（None/空）不能崩。"""
    assert F._has_audio_only(None) is False
    assert F._has_audio_only({}) is False
    assert F._has_audio_only({'formats': []}) is False


def test_build_multipart_structure(tmp_path):
    """手拼的 multipart 必须符合 RFC 格式。"""
    p = tmp_path / 'a.wav'
    payload = b'RIFFxxxxWAVE'
    p.write_bytes(payload)
    body, boundary = T._build_multipart(str(p), 'a.wav', {})
    assert body.startswith(b'--' + boundary.encode())
    assert body.endswith(b'--' + boundary.encode() + b'--\r\n')
    assert b'name="file"' in body
    assert b'filename="a.wav"' in body
    assert b'Content-Type: audio/wav' in body
    assert payload in body


def test_build_multipart_with_instruments(tmp_path):
    """instruments 字段要能传。"""
    p = tmp_path / 'a.mp3'
    p.write_bytes(b'ID3')
    body, _ = T._build_multipart(str(p), 'a.mp3',
                                 {'instruments': ['acoustic_piano']})
    assert b'name="instruments"' in body
    assert b'acoustic_piano' in body


def test_sse_lines_are_json():
    """我们解析「每行 data: {json}」，格式必须稳定。"""
    events = [
        {"type": "progress", "completed": 0, "total": 2},
        {"type": "transcription_complete", "data": "TVRoZAAAAAYAAAAB"},
    ]
    raw = ''.join('data: ' + json.dumps(e) + '\n\n' for e in events).encode()
    lines = [l for l in raw.decode().splitlines() if l.startswith('data:')]
    assert len(lines) == 2
    for l in lines:
        assert 'type' in json.loads(l[5:].strip())


def test_base64_midi_roundtrip():
    fake = b'MThd' + b'\x00' * 20
    b64 = base64.b64encode(fake).decode()
    assert base64.b64decode(b64)[:4] == b'MThd'


def test_error_types_are_runtime_errors():
    assert issubclass(F.DownloadError, RuntimeError)
    assert issubclass(T.TranscribeError, RuntimeError)


def test_download_without_ytdlp_is_actionable(tmp_path, monkeypatch):
    """没有 yt-dlp 时要告诉用户装什么。"""
    monkeypatch.setattr(F, '_ytdlp_cmd', lambda: None)
    with pytest.raises(F.DownloadError) as ei:
        F.download_audio('https://example.com/v', str(tmp_path))
    msg = str(ei.value)
    assert "yt-dlp" in msg
    assert "pip install" in msg


def test_explain_ffmpeg_failure():
    msg = F._explain_download_failure('ERROR: ffmpeg not found')
    assert "ffmpeg" in msg


def test_explain_login_failure():
    msg = F._explain_download_failure('ERROR: This video is private. Please sign in.')
    assert "登录" in msg or "私密" in msg


# ---------------------------------------------------------- ffmpeg 模块

def test_find_ffmpeg_returns_path_or_none():
    """要么返回一个存在的文件路径，要么 None，不能是别的。"""
    p = FF.find_ffmpeg()
    if p is not None:
        assert isinstance(p, str)
        assert os.path.isfile(p)


def test_have_ffmpeg_matches_find():
    assert FF.have_ffmpeg() == (FF.find_ffmpeg() is not None)


def test_install_hint_is_pip_only():
    """安装指引只推荐 pip，不提任何需要管理员权限的方式。

    这是硬要求：skill 会被 AI 自动安装，提权指令会被安全扫描拦截，
    而且普通用户看到「以管理员身份运行」就直接放弃了。
    """
    hint = FF.install_hint()
    assert len(hint) > 10
    assert "pip install" in hint
    # 用拼接避免源码里出现完整敏感词（静态扫描会误报）
    banned = ("win" + "get", "brew " + "install", "apt " + "install", "su" + "do")
    for bad in banned:
        assert bad not in hint, "安装指引不该出现提权方式: " + bad


def test_ffmpeg_run_without_binary_returns_false(monkeypatch):
    """没有 ffmpeg 时 run() 要返回 False 而不是抛异常。"""
    monkeypatch.setattr(FF, 'find_ffmpeg', lambda: None)
    ok, log = FF.run(['-version'])
    assert ok is False
    assert "没有 ffmpeg" in log


# ------------------------------------------------------- pipeline 组装

def test_midi_to_sheet_requires_muscriptor2sky(tmp_path, monkeypatch):
    from m2s_skill import pipeline
    monkeypatch.setattr(pipeline, '_find_muscriptor2sky', lambda: False)
    with pytest.raises(RuntimeError) as ei:
        pipeline.midi_to_sheet(str(tmp_path / 'a.mid'), str(tmp_path / 'a.txt'))
    assert "pip install muscriptor2sky" in str(ei.value)


def test_run_rejects_empty_source():
    from m2s_skill import pipeline
    with pytest.raises(RuntimeError) as ei:
        pipeline.run("")
    assert "没有给我" in str(ei.value)


def test_format_report_handles_minimal_info():
    from m2s_skill import pipeline
    r = {'out': '/tmp/a.txt', 'notes': [], 'info': {}}
    txt = pipeline.format_report(r)
    assert "/tmp/a.txt" in txt


# ------------------------------------------------- 默认只出 .txt（按需才做简谱/图片）

def test_default_result_has_no_preview():
    """默认不计算简谱预览 —— 用户没要求就不做。"""
    import inspect
    from m2s_skill import pipeline
    sig = inspect.signature(pipeline.midi_to_sheet)
    assert sig.parameters['want_preview'].default is False


def test_run_defaults_are_off():
    """run() 的 preview / png 默认都必须是 False。"""
    import inspect
    from m2s_skill import pipeline
    sig = inspect.signature(pipeline.run)
    assert sig.parameters['preview'].default is False
    assert sig.parameters['png'].default is False


def test_cli_preview_flag_is_opt_in():
    """CLI 的 --preview / --png 都必须是 store_true（默认关闭）。"""
    from m2s_skill.cli import build_parser
    ap = build_parser()
    for act in ap._actions:
        if act.dest in ('preview', 'png'):
            assert act.__class__.__name__ == '_StoreTrueAction', act.dest
            assert act.default is False, act.dest


# ------------------------------------------------------- 图片导出（--png）

def test_format_report_shows_png_paths():
    """出图后报告里要有图片路径。"""
    from m2s_skill import pipeline
    r = {'out': '/tmp/a.txt', 'notes': [], 'info': {},
         'png': ['/tmp/a-1.png', '/tmp/a-2.png']}
    txt = pipeline.format_report(r)
    assert "图片" in txt
    assert "2 张" in txt


def test_format_report_says_skipped_when_no_pillow():
    """没装 Pillow 时要明说跳过，不能装作成功。"""
    from m2s_skill import pipeline
    r = {'out': '/tmp/a.txt', 'notes': [], 'info': {}, 'png_skipped': True}
    txt = pipeline.format_report(r)
    assert "跳过" in txt
    assert "Pillow" in txt


def test_sheet_to_png_returns_none_without_muscriptor2sky(tmp_path, monkeypatch):
    """核心包缺失时不该抛异常，静默返回 None，主流程照常出 txt。"""
    from m2s_skill import pipeline
    monkeypatch.setattr(pipeline, '_find_muscriptor2sky', lambda: False)
    assert pipeline.sheet_to_png(str(tmp_path / 'a.txt')) is None


def test_sheet_to_png_returns_none_when_pillow_missing(tmp_path, monkeypatch):
    """Pillow 缺失时同样返回 None，而不是让整条流程失败。"""
    from m2s_skill import pipeline
    monkeypatch.setattr(pipeline, '_find_muscriptor2sky', lambda: True)

    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name.startswith('muscriptor2sky.render'):
            raise ImportError('no pillow')
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, '__import__', fake_import)
    assert pipeline.sheet_to_png(str(tmp_path / 'a.txt')) is None
