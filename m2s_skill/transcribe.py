# -*- coding: utf-8 -*-
"""
muscriptor API 客户端
=====================

直接调用 muscriptor.kyutai.org 的 /transcribe 接口，把音频转成 MIDI。

为什么不用浏览器自动化
----------------------
实测确认 muscriptor 是「浏览器 + 服务端」架构：前端只负责解码音频、
上传文件、渲染结果，真正的转谱推理在服务端。浏览器里唯一的上传动作是：

    POST /transcribe   multipart/form-data  (file, 可选 instruments)
    ->  text/event-stream，逐条 SSE

所以只要按同样的方式发请求，就能拿到同样的结果，不需要开浏览器。
这样 skill 才能做到「一条命令跑完」，也才能在无图形界面的环境里工作。

服务端返回的事件流（每条一行 data: {json}）：

    {"type": "progress", "completed": n, "total": m}
    {"type": "start", "pitch": 60, "start_time": 0.5, "index": 0, "instrument": "acoustic_piano"}
    {"type": "end",   "end_time": 1.2, "start_event_index": 0}
    {"type": "transcription_complete", "data": "<base64 MIDI>", "beat_grid": {...} | null}

其中 data 就是标准 MIDI 文件的 base64，可以直接交给 muscriptor2sky。

注意：这是第三方公共服务，接口没有公开文档，随时可能变。
本模块把「协议细节」全部收在这里，万一接口变了只改这一个文件。
"""
from __future__ import annotations

import base64
from contextlib import closing
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
import uuid

DEFAULT_ENDPOINT = "https://muscriptor.kyutai.org"
TRANSCRIBE_PATH = "/transcribe"
HEALTH_PATH = "/health"
INSTRUMENTS_PATH = "/instruments"

# 用户代理：保持和浏览器一致，避免被当作脚本拒绝
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


class TranscribeError(RuntimeError):
    """转谱失败。message 是给最终用户看的中文说明。"""


class _ServerBusy(Exception):
    """服务端忙（429/503），可重试。"""


def _build_multipart(file_path, file_name, fields):
    """返回请求体迭代器、边界和字节数。每次重试都会重新打开文件。"""
    boundary = "----m2sskill" + uuid.uuid4().hex
    parts = []
    for key, value in (fields or {}).items():
        values = value if isinstance(value, (list, tuple)) else (value,)
        for item in values:
            parts.append(
                '--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
                % (boundary, key, item)
            )
    ext = os.path.splitext(file_name)[1].lower()
    ctype = {".wav": "audio/wav", ".mp3": "audio/mpeg"}.get(ext)
    ctype = ctype or mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    file_name = file_name.replace('"', '%22').replace('\r', '%0D').replace('\n', '%0A')
    parts.append(
        '--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
        'Content-Type: %s\r\n\r\n' % (boundary, file_name, ctype)
    )
    header = ''.join(parts).encode('utf-8')
    footer = ('\r\n--%s--\r\n' % boundary).encode('ascii')
    length = len(header) + os.path.getsize(file_path) + len(footer)

    def chunks():
        yield header
        with open(file_path, 'rb') as stream:
            yield from iter(lambda: stream.read(128 * 1024), b'')
        yield footer

    return chunks(), boundary, length


def check_server(endpoint=DEFAULT_ENDPOINT, timeout=15):
    """检查服务是否在线。返回 True/False，不抛异常。"""
    url = endpoint.rstrip("/") + HEALTH_PATH
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def list_instruments(endpoint=DEFAULT_ENDPOINT, timeout=20):
    """取服务端支持的乐器列表（用于只保留钢琴轨）。"""
    url = endpoint.rstrip("/") + INSTRUMENTS_PATH
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data.get("instruments", [])


def transcribe(audio_path, endpoint=DEFAULT_ENDPOINT, instruments=None,
               timeout=900, on_progress=None, retries=2):
    """把音频文件转成 MIDI 字节。

    参数
    ----
    audio_path : str      音频文件路径（mp3/wav/flac/m4a 等）
    instruments: list     只要这些乐器（例如 ["acoustic_piano"]）。
                          传 None 表示全部保留。
    on_progress: callable 进度回调，签名 (completed, total, message)
    retries    : int      服务忙（429/503）时自动重试次数

    返回
    ----
    (midi_bytes, meta)  meta 含 bpm / beats_per_bar / onset_delay 等
    """
    if not os.path.isfile(audio_path):
        raise TranscribeError("找不到音频文件：%s" % audio_path)

    fields = {}
    if instruments:
        fields["instruments"] = list(instruments)

    if not isinstance(retries, int) or retries < 0:
        raise ValueError('retries 须为非负整数')
    for attempt in range(retries + 1):
        try:
            return _transcribe_once(
                audio_path, endpoint, fields, timeout, on_progress
            )
        except _ServerBusy as e:
            if attempt < retries:
                wait = min(60, 5 * (attempt + 1))
                if on_progress:
                    on_progress(0, 1, "服务繁忙，%d 秒后重试（第 %d 次）" % (wait, attempt + 1))
                time.sleep(wait)
                continue
            raise TranscribeError(
                "转谱服务当前繁忙，请稍后再试。\n"
                "如果一直失败，可以改用网页版手动转：https://muscriptor.kyutai.org/"
            ) from e


def _transcribe_once(audio_path, endpoint, fields, timeout, on_progress):
    body, boundary, length = _build_multipart(
        audio_path, os.path.basename(audio_path), fields
    )
    url = endpoint.rstrip("/") + TRANSCRIBE_PATH
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "multipart/form-data; boundary=%s" % boundary,
            "Content-Length": str(length),
            "User-Agent": _UA,
            "Origin": endpoint.rstrip("/"),
            "Referer": endpoint.rstrip("/") + "/",
            "X-Client-Id": "m2s-skill-" + uuid.uuid4().hex[:12],
        },
    )

    try:
        with closing(body):
            resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        with e:
            if e.code in (429, 503, 502):
                raise _ServerBusy("HTTP %d" % e.code) from e
            detail = ""
            try:
                payload = json.loads(e.read().decode("utf-8", "replace"))
                detail = str(payload.get("detail", ""))
            except (ValueError, AttributeError):
                pass
            raise TranscribeError(
                "转谱服务返回错误 HTTP %d%s" % (e.code, ("：" + detail) if detail else "")
            ) from e
    except urllib.error.URLError as e:
        raise TranscribeError(
            "连不上转谱服务（%s）。\n请检查网络，或改用网页版：https://muscriptor.kyutai.org/"
            % e.reason
        )

    midi_bytes = None
    meta = {}
    started = time.monotonic()

    with resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload:
                continue
            try:
                ev = json.loads(payload)
            except json.JSONDecodeError:
                continue

            if not isinstance(ev, dict):
                continue
            etype = ev.get("type")
            if etype == "error":
                raise TranscribeError("转谱服务报错：" + str(ev.get("message") or ev.get("error") or "未知错误"))
            if etype == "progress":
                if on_progress:
                    on_progress(
                        ev.get("completed", 0), ev.get("total", 1),
                        "转谱中 %s/%s" % (ev.get("completed", 0), ev.get("total", 1)),
                    )
            elif etype == "transcription_complete":
                data = ev.get("data")
                if not data:
                    raise TranscribeError("服务端返回成功但没带 MIDI 数据")
                try:
                    midi_bytes = base64.b64decode(data)
                except (ValueError, TypeError) as exc:
                    raise TranscribeError("服务端返回的 MIDI 编码无效") from exc
                grid = ev.get("beat_grid") or {}
                if not isinstance(grid, dict):
                    grid = {}
                meta = {
                    "bpm": grid.get("bpm"),
                    "beats_per_bar": grid.get("beats_per_bar"),
                    "onset_delay": grid.get("onset_delay", 0),
                    "has_beat_grid": bool(grid),
                    "elapsed_s": round(time.monotonic() - started, 1),
                }

    if midi_bytes is None:
        raise TranscribeError(
            "转谱没有完成（服务端没有返回 MIDI）。\n"
            "可能是音频太长或格式不支持，试试换个文件，或用网页版。"
        )
    if midi_bytes[:4] != b"MThd":
        raise TranscribeError("服务端返回的数据不是标准 MIDI")
    return midi_bytes, meta
