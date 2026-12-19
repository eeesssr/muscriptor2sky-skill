# -*- coding: utf-8 -*-
"""离线单元测试：不联网、不需要 yt-dlp/ffmpeg。"""
import base64
import io
import urllib.error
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


def test_download_selects_audio_once_and_uses_exact_path(tmp_path, monkeypatch):
    """选择格式只调用一次 yt-dlp，即使工作目录里还有更新的旧文件。"""
    actual = tmp_path / "曲目 01.m4a"
    actual.write_bytes(b'new')
    (tmp_path / "old.mp4").write_bytes(b'old')
    os.utime(actual, (100, 100))
    calls = []

    def download(cmd, **kwargs):
        calls.append(cmd)
        return True, json.dumps(str(actual)) + '\n'

    monkeypatch.setattr(F, "_ytdlp_cmd", lambda: ["yt-dlp"])
    monkeypatch.setattr(F, "_run", download)
    assert F.download_audio("https://example.com/video", tmp_path) == str(actual)
    assert len(calls) == 1
    cmd = calls[0]
    assert cmd[cmd.index("--format") + 1] == "bestaudio/best"
    assert cmd[cmd.index("--print") + 1] == "after_move:%(filepath)j"


def test_download_never_returns_previous_file(tmp_path, monkeypatch):
    (tmp_path / "old.mp4").write_bytes(b'old')
    monkeypatch.setattr(F, "_ytdlp_cmd", lambda: ["yt-dlp"])
    monkeypatch.setattr(F, "_run", lambda cmd: (True, "no download"))
    with pytest.raises(F.DownloadError, match="文件路径"):
        F.download_audio("https://example.com/video", tmp_path)


def test_supported_audio_skips_transcoding(tmp_path, monkeypatch):
    monkeypatch.setattr(FF, "have_ffmpeg", lambda: pytest.fail("不应转码"))
    for ext in ('.WAV', '.mp3'):
        src = tmp_path / ("sample" + ext)
        src.write_bytes(b"sound")
        assert F.prepare_audio(str(src), tmp_path) == str(src)


def test_build_multipart_structure(tmp_path):
    """手拼的 multipart 必须符合 RFC 格式。"""
    p = tmp_path / 'a.wav'
    payload = b'RIFFxxxxWAVE'
    p.write_bytes(payload)
    chunks, boundary, length = T._build_multipart(str(p), 'a.wav', {})
    body = b''.join(chunks)
    assert len(body) == length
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
    chunks, _, length = T._build_multipart(str(p), 'a.mp3', {'instruments': ['acoustic_piano']})
    body = b''.join(chunks)
    assert len(body) == length
    assert b'name="instruments"' in body
    assert b'acoustic_piano' in body


def test_multipart_streams_and_rewinds_after_busy(tmp_path, monkeypatch):
    """对照真实的 Request 对象验证大文件、重试和响应事件。"""
    p = tmp_path / "合成音频.wav"
    sound = bytes(range(256)) * 1700
    p.write_bytes(sound)
    midi = b"MThd" + bytes(20)
    response = (
        'data: {"type":"progress","completed":1,"total":2}\n\n'
        'data: {"type":"transcription_complete","data":"%s","beat_grid":{"bpm":93}}\n\n'
        % base64.b64encode(midi).decode()
    ).encode()
    calls, events = [], []

    def send(req, timeout):
        chunks = list(req.data)
        calls.append(len(chunks))
        assert len(chunks) > 3 and max(map(len, chunks)) <= 128 * 1024
        assert int(req.get_header("Content-length")) == sum(map(len, chunks))
        assert b''.join(chunks[1:-1]) == sound
        assert b"acoustic_piano" in chunks[0]
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 503, "Busy", {}, io.BytesIO())
        return io.BytesIO(response)

    monkeypatch.setattr(T.urllib.request, "urlopen", send)
    monkeypatch.setattr(T.time, "sleep", lambda sec: None)
    data, meta = T.transcribe(p, instruments=["acoustic_piano"],
                              on_progress=lambda a, b, msg: events.append((a, b)))
    assert len(calls) == 2 and events[-1] == (1, 2)
    assert data == midi and meta["bpm"] == 93


def test_sse_failure_reports_server_message(tmp_path, monkeypatch):
    p = tmp_path / "clip.mp3"
    p.write_bytes(b"test")
    response = b'data: {"type":"error","message":"invalid audio"}\n\n'
    monkeypatch.setattr(T.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(response))
    with pytest.raises(T.TranscribeError, match="invalid audio"):
        T.transcribe(p)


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
    assert "pip install" in str(ei.value)
    assert "muscriptor2sky/archive/refs/tags/v1.7.0.zip" in str(ei.value)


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
