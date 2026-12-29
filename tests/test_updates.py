"""No Internet access or package installation. Test the decision before any work."""
import io
import json
from collections import Counter
from pathlib import Path

import pytest
import muscriptor2sky
from muscriptor2sky.core import write_midi_file
from m2s_skill import pipeline, updates
from m2s_skill.cli import main

S, C = updates.SKILL, updates.CORE


def registry(monkeypatch, releases):
    calls = []

    def get(request, timeout):
        name = request.full_url.rstrip('/').split('/')[-1]
        assert name in (S, C) and request.full_url == f"https://pypi.org/simple/{name}/"
        assert request.data is None and request.get_method() == "GET" and 0 < timeout <= 3
        calls.append(name)
        response = releases[name]
        if isinstance(response, Exception):
            raise response
        if isinstance(response, bytes):
            return io.BytesIO(response)
        files = [{"filename": name.replace("-", "_") + "-" + v + "-py3-none-any.whl",
                  "yanked": yanked} for v, yanked in response]
        return io.BytesIO(json.dumps(dict(name=name, files=files)).encode())

    monkeypatch.setattr(updates, "urlopen", get)
    return calls


def midi(tmp_path):
    src = tmp_path / "私密曲名.mid"
    write_midi_file(src, [(0, 144, 60, 90), (120, 128, 60, 0)], 480)
    return src


def test_stable_numeric_versions_and_shadowed_modules(monkeypatch, capsys):
    import m2s_skill
    monkeypatch.setattr(m2s_skill, "__version__", "2.9.9")
    monkeypatch.setattr(muscriptor2sky, "__version__", "2.10.2")
    versions = [("2.9.9", False), ("2.10.0", False), ("2.11.0rc1", False),
                ("2.12.0", ""), ("2.13.0", True), ("2.14.0", "withdrawn")]
    registry(monkeypatch, {S: versions, C: versions + [("3.0.0", False)]})
    assert main(["--check-updates"]) == 3
    output = capsys.readouterr()
    assert "2.9.9" in output.err and "2.10.0" in output.err
    assert "2.10.2" in output.out and "3.0.0" not in output.out
    assert "2.14" not in output.err and "2.11" not in output.err


@pytest.mark.parametrize("source", ["private.mid", "private.txt", "private.mp3", "https://example.org/private"])
def test_update_pauses_before_any_work_even_in_quiet_mode(tmp_path, monkeypatch, capsys, source):
    calls = registry(monkeypatch, {S: [("2.4.0", False)], C: [("2.5.0", False)]})
    def unexpected(*args, **kwargs):
        pytest.fail("processing started before approval")
    monkeypatch.setattr(pipeline, "run", unexpected)
    monkeypatch.setattr(pipeline.tempfile, "TemporaryDirectory", unexpected)
    out = tmp_path / "output"
    assert main([source, "--quiet", "--force", "-o", str(out)]) == 3
    output = capsys.readouterr()
    assert output.out == "" and "2.4.0" in output.err and "2.5.0" in output.err
    assert "是否" in output.err and "private" not in output.err
    assert not out.exists()
    assert Counter(calls) == {S: 1, C: 1}


def test_decline_only_applies_once_and_approval_requires_a_new_version(tmp_path, monkeypatch):
    import m2s_skill
    src = midi(tmp_path)
    args = [str(src), "-o", str(tmp_path / "out"), "--png", "--png-mode", "both"]
    calls = registry(monkeypatch, {S: [("2.4.0", False)], C: [("2.0.0", False)]})
    assert main(args) == 3
    assert main(args + ["--keep-current"]) == 0
    assert len(list((tmp_path / "out").glob("*.png"))) == 2
    assert main(args) == 3
    # Simulate the user approving and installing the release. Never invoke pip here.
    monkeypatch.setattr(m2s_skill, "__version__", "2.4.0")
    assert main([str(src), "-o", str(tmp_path / "after")]) == 0
    assert Counter(calls) == {S: 4, C: 4}


def test_core_update_survives_partial_network_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(muscriptor2sky, "__version__", "2.2.2")
    registry(monkeypatch, {S: TimeoutError(), C: [("2.10.0", False)]})
    src = midi(tmp_path)
    assert main([str(src), "-o", str(tmp_path)]) == 3
    err = capsys.readouterr().err
    assert "无法确认" in err and "2.10.0" in err
    assert not src.with_suffix(".txt").exists()


def test_unreachable_or_bad_index_warns_but_converts(tmp_path, monkeypatch, capsys):
    registry(monkeypatch, {S: OSError("offline"), C: b"not JSON"})
    assert main(["--check-updates"]) == 1
    capsys.readouterr()
    src = midi(tmp_path)
    assert main([str(src), "--quiet", "-o", str(tmp_path)]) == 0
    output = capsys.readouterr()
    assert output.out.strip() == str(src.with_suffix(".txt"))
    assert output.err.count("无法确认") == 2
    assert src.with_suffix(".txt").exists()


def test_offline_is_explicit_and_local_midi_only(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("offline operation attempted a network request")
    monkeypatch.setattr(updates, "urlopen", forbidden)
    assert main([str(midi(tmp_path)), "--offline", "-o", str(tmp_path)]) == 0
    with pytest.raises(SystemExit) as error:
        main(["https://example.org/private.mid", "--offline"])
    assert error.value.code == 2


def test_python_entry_points_stop_before_upload_and_do_not_cache(tmp_path, monkeypatch):
    src = midi(tmp_path)
    calls = registry(monkeypatch, {S: [("2.10.0", False)], C: [("2.0.0", False)]})
    monkeypatch.setattr(pipeline.F, "prepare_audio", lambda *a, **k: pytest.fail("download"))
    monkeypatch.setattr(pipeline.T, "transcribe", lambda *a, **k: pytest.fail("upload"))
    with pytest.raises(updates.UpdateAvailable):
        pipeline.run("https://example.org/private", out_dir=tmp_path / "external")
    assert not (tmp_path / "external").exists()
    with pytest.raises(updates.UpdateAvailable):
        pipeline.midi_to_sheet(src, tmp_path / "unchecked.txt")
    assert not (tmp_path / "unchecked.txt").exists()
    with updates.checked_run(keep_current=True):
        result = pipeline.run(src, out_dir=tmp_path, png=True)
    assert Path(result["out"]).exists()
    with pytest.raises(updates.UpdateAvailable):
        pipeline.sheet_to_png(result["out"])
    assert Counter(calls) == {S: 4, C: 4}
