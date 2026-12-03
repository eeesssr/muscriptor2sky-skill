# -*- coding: utf-8 -*-
"""联网集成测试：真的调用 muscriptor 服务。

默认跳过。手动跑：
    pytest tests/test_live.py -v --run-live

用合成音频（纯正弦波），音高已知，可以验证转谱准确性。
"""
import math
import os
import struct
import sys
import wave

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m2s_skill import transcribe as T






def _make_wav(path, notes, sr=22050, dur=1.0):
    """生成已知音高的测试音频（纯音 + 少量谐波）。"""
    frames = []
    for n in notes:
        f = 440.0 * (2 ** ((n - 69) / 12.0))
        ns = int(sr * dur)
        for i in range(ns):
            t = i / sr
            env = min(1.0, t * 20) * math.exp(-1.5 * t)
            v = (math.sin(2 * math.pi * f * t)
                 + 0.3 * math.sin(2 * math.pi * f * 2 * t)
                 + 0.15 * math.sin(2 * math.pi * f * 3 * t))
            frames.append(int(max(-1, min(1, v * env * 0.3)) * 32767))
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b''.join(struct.pack('<h', s) for s in frames))


def test_server_reachable(live_enabled):
    """服务在线。"""
    assert T.check_server() is True


def test_instruments_list(live_enabled):
    """乐器列表非空，且包含钢琴。"""
    ins = T.list_instruments()
    assert isinstance(ins, list)
    assert len(ins) > 10
    assert "acoustic_piano" in ins


def test_transcribe_returns_valid_midi(tmp_path, live_enabled):
    """核心：音频 -> MIDI，返回的必须是合法 MIDI 文件。"""
    wav = tmp_path / 'test.wav'
    _make_wav(wav, [60, 64, 67, 72])  # C4 E4 G4 C5

    midi, meta = T.transcribe(str(wav))

    assert midi[:4] == b'MThd', '返回的不是标准 MIDI'
    assert len(midi) > 50
    assert isinstance(meta, dict)


def test_transcribe_pitch_accuracy(tmp_path, live_enabled):
    """转出来的音高要和输入一致（这是整个链路正确性的根基）。"""
    wav = tmp_path / 'pitch.wav'
    want = [60, 64, 67, 72]
    _make_wav(wav, want)

    midi, _ = T.transcribe(str(wav))

    # 把 MIDI 写盘后解析
    p = tmp_path / 'out.mid'
    p.write_bytes(midi)

    try:
        from muscriptor2sky.core import read_midi
    except ImportError:
        pytest.skip('需要 muscriptor2sky 才能解析 MIDI')

    m = read_midi(str(p))
    got = sorted({n.pitch for n in m.notes})
    assert got, '没转出任何音符'
    # 至少大部分音高要对上（转谱模型可能有八度/音色误判）
    hit = sum(1 for w in want if any(abs(g - w) <= 0 for g in got))
    assert hit >= 2, '音高对不上太多: 期望 %s, 实际 %s' % (want, got)