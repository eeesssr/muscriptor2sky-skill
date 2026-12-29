"""在本地用真实转换器验证 Skill 入口。下载与转谱服务由测试替身提供。"""
from pathlib import Path

import pytest

import muscriptor2sky
from muscriptor2sky.core import read_sky, write_midi_file
from m2s_skill import pipeline
from m2s_skill.cli import main


def _midi(path, pitches=(48, 60, 64, 67), starts=(0, 0, 0, 0)):
    events = []
    for p, tick in zip(pitches, starts):
        events.extend([(tick, 0x90, p, 90), (tick + 120, 0x80, p, 64)])
    write_midi_file(str(path), events, 480)
    return path


def test_local_midi_works_offline_and_merges_before_limit(tmp_path, monkeypatch):
    def unexpected(*a, **kw):
        pytest.fail("本地 MIDI 不应联网或转码")
    monkeypatch.setattr(pipeline.F, "prepare_audio", unexpected)
    monkeypatch.setattr(pipeline.T, "transcribe", unexpected)
    source = _midi(tmp_path / "原曲.mid")
    folder = tmp_path / "output"
    result = pipeline.run(source, out_dir=folder, transpose="none", max_poly=3)
    assert result["work_dir"] is None
    assert list(folder.iterdir()) == [folder / "原曲.txt"]
    assert result["verify"]["polyphony"] == 3
    assert result["info"]["stat"]["merged"] == 1
    assert [k for _, _, k in read_sky(result["out"])[0]["notes"]] == [0, 2, 4]
    assert "preview" not in result and "png" not in result
    assert "旋律可弹性" in pipeline.format_report(result)


def test_cli_passes_grid_bpm_root_and_preview(tmp_path, capsys):
    source = _midi(tmp_path / "src.mid", [57, 59, 61], [0, 10, 480])
    argv = [str(source), "-o", str(tmp_path), "--grid", "0", "--bpm", "60",
            "--root", "57", "--transpose", "none", "--preview"]
    assert main(argv) == 0
    song = read_sky(tmp_path / "src.txt")[0]
    assert song["notes"] == [(0, 1, 0), (21, 1, 1), (1000, 1, 2)]
    output = capsys.readouterr().out
    assert "可能不兼容" in output and "简谱预览" in output
    assert "强制恒速 60 BPM" in output


def test_report_and_image_use_midi_tempo_not_grid(tmp_path, monkeypatch):
    from muscriptor2sky import render
    source = _midi(tmp_path / "sixteenths.mid", starts=(0, 120, 240, 360))
    headers = []
    draw = render._draw_text

    def capture(d, xy, text, *args, **kwargs):
        headers.append(text)
        return draw(d, xy, text, *args, **kwargs)

    monkeypatch.setattr(render, "_draw_text", capture)
    result = pipeline.run(source, out_dir=tmp_path, png=True)
    assert read_sky(result["out"])[0]["bpm"] == 480
    report = pipeline.format_report(result)
    assert "MIDI 速度 120 BPM" in report and "谱面 BPM" not in report
    assert not any("480 BPM" in text or "BPM 480" in text for text in headers)
    if hasattr(render.RenderOptions, "tempo"):
        assert any("120 BPM" in text for text in headers)


def test_tiny_tempo_change_shows_one_rounded_speed(tmp_path):
    result = pipeline.run(_midi(tmp_path / "test.mid"), out_dir=tmp_path)
    result["info"]["tempo"] = dict(initial=97.99998, min=97.99982, max=97.99998, forced=False)
    report = pipeline.format_report(result)
    assert "MIDI 速度 98 BPM" in report and "速度范围" not in report


def test_tempo_changes(tmp_path):
    # 两拍 120，随后 80。TXT 时间网格为 240。
    track = bytes.fromhex("00 90 3c 64 01 80 3c 00 83 5f 90 3e 64 01 80 3e 00 "
                          "83 5f ff 51 03 0b 71 b0 00 90 40 64 01 80 40 00 "
                          "83 5f 90 41 64 01 80 41 00 00 ff 2f 00")
    source = tmp_path / "variable.mid"
    source.write_bytes(b"MThd\0\0\0\x06\0\0\0\x01\x01\xe0MTrk" + len(track).to_bytes(4, "big") + track)
    result = pipeline.run(source, out_dir=tmp_path)
    assert result["info"]["bpm"] == 240
    report = pipeline.format_report(result)
    assert "起始 120 BPM（变速）" in report and "80–120 BPM" in report


def test_dual_tracks_local_and_transcribed(tmp_path, monkeypatch):
    # Lower melody and higher accompaniment on the same MIDI channel.
    data = bytearray(b"MThd\0\0\0\x06\0\1\0\2\1\xe0")
    for name, pitch in [(b"Chords", 67), (b"Melody", 60)]:
        track = b"\0\xff\x03\x06" + name + bytes([0, 144, pitch, 90, 120, 128, pitch, 0, 0, 255, 47, 0])
        data.extend(b"MTrk" + len(track).to_bytes(4, "big") + track)
    source = tmp_path / "parts.mid"
    source.write_bytes(data)
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **kw: "test.wav")
    monkeypatch.setattr(pipeline.T, "transcribe", lambda *a, **kw: (bytes(data), {}))
    for i, src in enumerate([source, "test.wav"]):
        r = pipeline.run(src, out_dir=tmp_path / str(i), work_dir=tmp_path, preview=True,
                         png=True, png_mode="numbers")
        assert read_sky(r["out"])[0]["notes"] == [(0, 1, 0), (0, 2, 4)]
        assert "旋律 1 音（1Key）" in pipeline.format_report(r)
        assert "和弦 1 音（2Key）" in pipeline.format_report(r)
        assert "旋律 1  和弦 5" in r["preview"]
        assert Path(r["png"][0]).is_file()


def test_virtual_pair_budget_and_optional_png(tmp_path):
    source = _midi(tmp_path / "src.mid", [61], [0])
    opts = dict(out_dir=tmp_path, transpose="none", virtual_notes=True)
    assert pipeline.run(source, max_poly=2, **opts)["verify"]["polyphony"] == 1
    result = pipeline.run(source, max_poly=3, png=True, png_mode="numbers", force=True, **opts)
    assert result["verify"]["polyphony"] == 3
    assert Path(result["png"][0]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_audio_route_calls_same_converter(tmp_path, monkeypatch):
    payload = _midi(tmp_path / "result.mid").read_bytes()
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **kw: "test.wav")
    monkeypatch.setattr(pipeline.T, "transcribe", lambda *a, **kw: (payload, {}))
    result = pipeline.run("demo.mp3", work_dir=tmp_path, out_dir=tmp_path, name="test",
                          transpose="none", max_poly=3)
    assert result["verify"]["polyphony"] == 3
    assert Path(result["midi"]).read_bytes() == payload


def test_incompatible_core_stops_before_download(tmp_path, monkeypatch):
    monkeypatch.setattr(muscriptor2sky, "__version__", "2.2.0")
    monkeypatch.setattr(muscriptor2sky, "CORE_VERSION", "2.2.0")
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **kw: pytest.fail("不应下载"))
    with pytest.raises(RuntimeError, match="2.2.2"):
        pipeline.run("https://example.com/test", out_dir=tmp_path)


@pytest.mark.parametrize("bad", [
    {"root": 104}, {"grid": float("nan")}, {"bpm": 0}, {"transpose": "invalid"},
    {"max_poly": -1}, {"pitch_level": 12}, {"png": True, "png_max_rows": -1},
])
def test_bad_option_stops_before_audio(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **kw: pytest.fail("不应下载"))
    with pytest.raises(ValueError):
        pipeline.run("https://example.com/test", out_dir=tmp_path, **bad)


@pytest.mark.parametrize("fail", [False, True])
def test_cli_cleans_only_intermediate_files(tmp_path, monkeypatch, fail):
    uploaded = []
    payload = _midi(tmp_path / "result.mid").read_bytes()
    source = tmp_path / "原曲.wav"
    source.write_bytes(b"local audio")

    def prepare(src, work_dir, **kwargs):
        uploaded.append(Path(work_dir) / "audio.mp3")
        uploaded[0].write_bytes(b"temporary")
        return str(uploaded[0])

    def transcribe(*args, **kwargs):
        if fail:
            raise pipeline.T.TranscribeError("转谱中断")
        return payload, {}

    monkeypatch.setattr(pipeline.F, "prepare_audio", prepare)
    monkeypatch.setattr(pipeline.T, "transcribe", transcribe)
    result = main([str(source), "-o", str(tmp_path), "-n", "AC/DC: Live", "--quiet"])
    assert result == int(fail)
    assert source.read_bytes() == b"local audio"
    assert not uploaded[0].parent.exists()
    out = tmp_path / "AC_DC_ Live.txt"
    assert out.exists() == (not fail)
    if not fail:
        assert read_sky(out)[0]["name"] == "AC/DC: Live"

@pytest.mark.parametrize("mode,width", [("keys", 1068), ("numbers", 708)])
def test_png_default_vertical_and_optional_pages(tmp_path, mode, width):
    from PIL import Image
    source = _midi(tmp_path / "many.mid", [60]*257, [i*480 for i in range(257)])
    assert main([str(source), "-o", str(tmp_path), "--png", "--png-mode", mode]) == 0
    filename = "many_格子谱.png" if mode == "keys" else "many_简谱.png"
    assert list(tmp_path.glob("*.png")) == [tmp_path / filename]
    with Image.open(tmp_path / filename) as picture:
        picture.load()
        assert picture.width == width
        assert picture.height > 2 * width
    report = pipeline.run(source, out_dir=tmp_path, png=True, png_mode=mode, png_max_rows=8, force=True)
    assert len(report["png"]) == 5


def test_export_both_formats(tmp_path, capsys):
    source = _midi(tmp_path / "夜.练习.mid")
    assert main([str(source), "-o", str(tmp_path), "--png", "--png-mode", "both", "--quiet"]) == 0
    files = [Path(line) for line in capsys.readouterr().out.splitlines()]
    assert [p.name for p in files] == ["夜.练习.txt", "夜.练习_格子谱.png", "夜.练习_简谱.png"]
    assert all(p.is_file() for p in files)


def test_missing_native_core_stops_before_upload(tmp_path, monkeypatch):
    monkeypatch.delattr(muscriptor2sky, "CORE_VERSION")
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **kw: pytest.fail("不应下载"))
    with pytest.raises(RuntimeError, match="Rust"):
        pipeline.run("https://example.com/test", out_dir=tmp_path)


def test_local_and_transcribed_midi_use_same_native_bytes(tmp_path, monkeypatch):
    from muscriptor2sky import _native
    source = _midi(tmp_path / "local.mid", [60, 61, 64], [0, 480, 960])
    calls = []
    native_call = _native.call

    def capture(request, data):
        if '"convert"' in request:
            calls.append(data)
        return native_call(request, data)

    monkeypatch.setattr(_native, "call", capture)
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **kw: "input.wav")
    monkeypatch.setattr(pipeline.T, "transcribe", lambda *a, **kw: (source.read_bytes(), {}))
    local = pipeline.run(source, out_dir=tmp_path / "a", name="demo")
    audio = pipeline.run("input.wav", work_dir=tmp_path, out_dir=tmp_path / "b", name="demo")
    assert calls == [source.read_bytes()] * 2
    assert Path(local["out"]).read_bytes() == Path(audio["out"]).read_bytes()


def test_existing_result_and_requested_png_failure(tmp_path, monkeypatch):
    source = _midi(tmp_path / "song.mid")
    target = tmp_path / "song.txt"
    target.write_bytes(b"keep")
    argv = [str(source), "-o", str(tmp_path), "--quiet"]
    assert main(argv) == 1
    assert target.read_bytes() == b"keep"
    monkeypatch.setattr(pipeline, "sheet_to_png", lambda *a, **k: None)
    assert main(argv + ["--force", "--png"]) == 1
    assert read_sky(target)[0]["notes"]
    assert main(argv + ["--force"]) == 0


def test_low_drift_and_musical_bars_through_skill(tmp_path, monkeypatch, capsys):
    from muscriptor2sky import render
    source = tmp_path / "drift.mid"
    events = [(t, st, 60, v) for i in range(1153)
              for t, st, v in [(i*480, 144, 90), (i*480+60, 128, 0)]]
    write_midi_file(source, events, 480, tempo_us=145631)
    assert main([str(source), "-o", str(tmp_path), "--low-drift"]) == 0
    assert "最大偏差 2 ms" in capsys.readouterr().out
    assert len(read_sky(tmp_path / "drift.txt")[0]["notes"]) == 1153
    src = _midi(tmp_path / "meter.mid", [60]*33, [120*i for i in range(33)])
    labels = []
    draw = render._draw_text
    def capture(d, xy, text, *args, **kwargs):
        if text.startswith("["):
            labels.append(text)
        return draw(d, xy, text, *args, **kwargs)
    monkeypatch.setattr(render, "_draw_text", capture)
    exports = pipeline.run(src, out_dir=tmp_path, png=True, png_mode="both")
    assert len(exports["png"]) == 2
    assert labels == ["[1]", "[1]", "[2]", "[2]", "[3]"]*2


def test_local_sheet_restore_is_offline_and_protected(tmp_path, monkeypatch):
    from muscriptor2sky import core
    import json
    data = [dict(bpm=12000,songNotes=[dict(time=t,key="1Key0") for t in (0,55,220)])]
    source = tmp_path / "restore.txt"
    source.write_text(json.dumps(data), encoding="utf8")
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a,**kw:pytest.fail("no upload"))
    dest = tmp_path / "restore-restored.mid"
    args = [str(source), "--offline", "-o",str(tmp_path)]
    assert main(args) == 0
    assert [n.dur/96 for n in core.read_midi(dest).notes] == [55,100,100]
    assert main(args) == 1
    assert main(args+["--note-ms","130","--force","--png","--png-mode","both","--preview"]) == 0
    assert [n.dur/96 for n in core.read_midi(dest).notes] == [55,130,130]
    assert len(list(tmp_path.glob("*.png")))==2
    assert json.loads(source.read_text(encoding="utf8"))==data
