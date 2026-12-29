# -*- coding: utf-8 -*-
"""
一条龙编排：链接/音频 -> 音频 -> MIDI -> 光遇琴谱
================================================

四个阶段：

  1. 取音频    链接 -> yt-dlp（优先纯音频流）-> 按需转码
  2. 转谱      音频 -> muscriptor API -> MIDI
  3. 转琴谱    MIDI -> m2sky-core (Rust) -> SkyStudio .txt（默认 C 调）
  4. 报告      整理成用户能看懂的一段话

MP3 和 WAV 可以直接上传。其余格式用 ffmpeg 提取音轨，转为单声道 MP3。
"""
from __future__ import annotations

import math
import os
import re
import tempfile
import time

from . import fetch as F
from . import transcribe as T
from .updates import checked_run


CORE_INSTALL = 'python -m pip install -U "muscriptor2sky>=2.2.2,<3"'


def _find_muscriptor2sky():
    """Only use the installed binding. A sibling source tree can lack a native module."""
    try:
        import muscriptor2sky  # noqa: F401
        return True
    except ImportError:
        return False


def _require_converter():
    """下载音频或调用转谱服务之前确认 Rust 扩展可用。"""
    if not _find_muscriptor2sky():
        raise RuntimeError("无法加载 muscriptor2sky 的 Rust 扩展。请安装对应平台的 wheel。\n" + CORE_INSTALL)
    import muscriptor2sky
    version = getattr(muscriptor2sky, "__version__", "")
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if (not match or not (2, 2, 2) <= tuple(map(int, match.groups())) < (3, 0, 0)
            or getattr(muscriptor2sky, "CORE_VERSION", None) != version
            or not callable(getattr(muscriptor2sky, "convert_file", None))):
        raise RuntimeError("需要 muscriptor2sky>=2.2.2,<3 和匹配的 Rust 内核，当前为 %s。\n%s"
                           % (version or "未知", CORE_INSTALL))
    return version


@checked_run()
def midi_to_sheet(midi_path, out_txt, name=None, author=None, transcribed=None,
                  pitch_level=0, max_poly=0, grid=0.25, want_preview=False,
                  root=60, transpose='auto', bpm=None, virtual_notes=False, force=False, low_drift=False,
                  include_rhythm=False):
    """MIDI -> SkyStudio 琴谱。默认 C 调（pitchLevel=0）。

    want_preview=False 时不算简谱预览 —— 用户没要求就别做多余的事。
    """
    _require_converter()

    import types
    from muscriptor2sky.core import convert_file, preview, skyr_parse

    args = types.SimpleNamespace(
        input=midi_path, out=out_txt, force=force,
        name=name or os.path.splitext(os.path.basename(midi_path))[0],
        author=author or '',
        arranged=None,
        transcribed=transcribed,
        bpm=bpm,
        bits_per_page=16,
        pitch_level=int(pitch_level or 0),
        virtual_notes=virtual_notes,
        encoding='utf-16',
        root=root,
        transpose=transpose,
        grid=grid,
        low_drift=low_drift,
        include_rhythm=include_rhythm,
        max_poly=max_poly,
    )
    notes, info = convert_file(midi_path, out_txt, args)
    verify = skyr_parse(out_txt)

    out = {
        'notes': notes,
        'info': info,
        'verify': verify,
        'out': out_txt,
    }
    if want_preview:
        out['preview'] = preview(notes)
    return out


@checked_run()
def sheet_to_png(txt_path, out_png=None, mode='keys', light=False, max_rows=0,
                 scale=2.0, title=None, force=False, tempo=None, rhythm=None, base_path=None):
    """琴谱 txt -> 图片。没装 Pillow 就返回 None，不影响主流程。"""
    if not _find_muscriptor2sky():
        return None
    try:
        from muscriptor2sky.render import RenderOptions, read_sky, save_sheet
    except ImportError:
        return None

    songs = read_sky(txt_path)
    opts = RenderOptions(mode=mode, light=light, cols_per_row=8, max_rows=max_rows,
                         scale=scale, title=title, tempo=tempo, rhythm=rhythm)
    try:
        return save_sheet(songs, opts, out_png, force=force, source=txt_path, base_path=base_path)
    except RuntimeError:
        # Pillow 没装。这是可选能力，不该让整条流程失败。
        return None


def is_local_midi(source):
    return not F.looks_like_url(source) and source.lower().endswith(('.mid', '.midi'))


def is_local_sheet(source):
    return not F.looks_like_url(source) and source.lower().endswith('.txt')


def _file_stem(title):
    """仅替换文件名中的特殊字符，保留琴谱内完整曲名。"""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', title).strip(' .') or 'sheet'
    if re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)', stem, re.I):
        stem = '_' + stem
    return stem


def _check_options(root, transpose, bpm, pitch_level, grid, max_poly, png, png_mode, png_max_rows):
    """尽早检查参数，避免下载和远程转谱结束后才发现错误。"""
    if not isinstance(root, int) or not 0 <= root <= 103:
        raise ValueError('--root 须在 0 到 103 之间')
    if transpose not in ('auto', 'none'):
        raise ValueError('--transpose 仅支持 auto 或 none')
    if bpm is not None and (not math.isfinite(bpm) or bpm <= 0):
        raise ValueError('--bpm 须为正数')
    if not 0 <= int(pitch_level or 0) <= 11:
        raise ValueError('--pitch-level 须在 0 到 11 之间')
    if not math.isfinite(grid) or grid < 0:
        raise ValueError('--grid 须为非负数')
    if not isinstance(max_poly, int) or max_poly < 0:
        raise ValueError('--max-poly 须为非负整数')
    if png and png_mode not in ('keys', 'numbers', 'both'):
        raise ValueError('--png-mode 仅支持 keys、numbers 或 both')
    if png and (not isinstance(png_max_rows, int) or png_max_rows < 0):
        raise ValueError('--png-max-rows 须为非负整数')


@checked_run()
def run(source, out_dir=None, name=None, author=None, transcribed=None,
        pitch_level=0, max_poly=0, grid=0.25, instruments=None,
        work_dir=None, on_step=None, on_progress=None, on_log=None,
        png=False, png_mode='keys', png_light=False, png_max_rows=0,
        preview=False, root=60, transpose='auto', bpm=None, virtual_notes=False, force=False, low_drift=False,
        note_ms=None, note_len=None, ppq=480):
    """跑完整流程。

    本地 SkyStudio TXT 还原为 MIDI，其余输入默认输出琴谱 TXT。
    简谱预览和图片都是**按需**的，用户没开口就不做。

    参数
    ----
    source : str  视频链接 / 音频文件 / 视频文件 / MIDI 文件 / 本地琴谱 TXT
    out_dir: str  输出目录（默认当前目录）
    instruments : list  只保留这些乐器，如 ['acoustic_piano']
    work_dir : str  中间文件目录。直接调用 run 会保留音频和 MIDI，供调用方使用。
                    本地 MIDI 默认无中间目录，返回的 work_dir 为 None。
    png : bool    是否额外导出图片（默认 False）
    preview : bool  是否计算简谱预览（默认 False）
    """
    t0 = time.monotonic()
    src = os.fspath(source or '').strip()
    if not src:
        raise RuntimeError("没有给我任何链接或文件")
    _require_converter()
    _check_options(root, transpose, bpm, pitch_level, grid, max_poly, png, png_mode, png_max_rows)
    is_midi_input = is_local_midi(src)
    reverse = is_local_sheet(src)
    if (is_midi_input or reverse) and not os.path.isfile(src):
        raise RuntimeError("找不到本地文件 " + src)
    if not reverse and (note_ms is not None or note_len is not None or ppq != 480):
        raise ValueError("音长和 PPQ 仅用于还原本地 TXT")
    if reverse and (bpm is not None or virtual_notes or low_drift or max_poly or pitch_level
                    or transpose != "auto" or grid != .25 or instruments):
        raise ValueError("TXT 还原使用谱面起音，请移除仅用于正向转谱的参数")
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    tmp = work_dir
    if not is_midi_input and not reverse:
        tmp = tmp or tempfile.mkdtemp(prefix='m2s-skill-')
        os.makedirs(tmp, exist_ok=True)

    def step(msg):
        if on_step:
            on_step(msg)

    result = {'steps': [], 'work_dir': tmp}

    if reverse:
        from types import SimpleNamespace
        from muscriptor2sky import core
        step("在本机还原 MIDI")
        filename = _file_stem(name or os.path.splitext(os.path.basename(src))[0]) + '-restored.mid'
        dest = os.path.join(out_dir, filename)
        args = SimpleNamespace(root=root, ppq=ppq, note_len=note_len, note_ms=note_ms, force=force)
        info = core.sky_to_midi(src, dest, args)
        result.update(out=dest, midi=dest, reverse=True, info=info)
        if preview:
            sheet = core.read_sky(src)[0]
            result['preview'] = core.preview([core.SkyNote(t, key, layer) for t, layer, key in sheet['notes']])
        if png:
            try:
                paths = sheet_to_png(src, base_path=dest,
                                     mode=png_mode, light=png_light, max_rows=png_max_rows,
                                     title=name, force=force)
                if not paths:
                    raise RuntimeError("请检查 Pillow 是否安装")
                result['png'] = paths
            except (OSError, ValueError, RuntimeError) as exc:
                raise RuntimeError(f"导图失败，MIDI 已保存到 {dest}。{exc}") from exc
        result['elapsed_s'] = round(time.monotonic()-t0, 1)
        step("完成")
        return result

    if is_midi_input:
        step("输入已经是 MIDI，跳过下载和转谱")
        midi_path = src
        result['steps'].append(('输入', 'MIDI 文件，直接转琴谱'))
    else:
        # ---------- 阶段 1：拿到可上传的音频 ----------
        if F.looks_like_url(src):
            step("正在下载视频…")
        audio = F.prepare_audio(
            src, tmp, on_log=on_log,
            on_note=lambda m: step(m),
        )
        result['audio'] = audio
        result['steps'].append(('音频', os.path.basename(audio)))

        # ---------- 阶段 2：音频 -> MIDI ----------
        step("正在转谱（音频 -> MIDI），这一步最慢…")
        midi_bytes, meta = T.transcribe(
            audio, instruments=instruments, on_progress=on_progress,
        )
        base = name or os.path.splitext(os.path.basename(audio))[0]
        midi_path = os.path.join(tmp, _file_stem(base) + '.mid')
        # A caller-supplied work directory may already contain the original MIDI.
        if os.path.exists(midi_path):
            with tempfile.NamedTemporaryFile(dir=tmp, prefix='m2s-', suffix='.mid', delete=False) as f:
                midi_path = f.name
                f.write(midi_bytes)
        else:
            with open(midi_path, 'xb') as f:
                f.write(midi_bytes)
        name = name or base
        result['midi'] = midi_path
        result['transcribe_meta'] = meta
        result['steps'].append(('转谱', '%d 字节 MIDI' % len(midi_bytes)))

    # ---------- 阶段 3：MIDI -> 琴谱 ----------
    step("正在转换成光遇 15 键琴谱…")
    if not name:
        name = os.path.splitext(os.path.basename(midi_path))[0]
    out_txt = os.path.join(out_dir, _file_stem(name) + '.txt')
    sheet = midi_to_sheet(
        midi_path, out_txt, name=name, author=author, transcribed=transcribed,
        pitch_level=pitch_level, max_poly=max_poly, grid=grid, low_drift=low_drift,
        include_rhythm=png, want_preview=preview, root=root, transpose=transpose, bpm=bpm, virtual_notes=virtual_notes, force=force,
    )
    result.update(sheet)
    result['midi'] = midi_path
    result['steps'].append(('琴谱', os.path.basename(out_txt)))

    # ---------- 阶段 4（可选）：琴谱 -> 图片 ----------
    if png:
        step("正在导出图片…")
        try:
            written = sheet_to_png(out_txt, mode=png_mode, light=png_light,
                                   max_rows=png_max_rows, title=name, force=force,
                                   tempo=sheet['info']['tempo'], rhythm=sheet['info'].get('rhythm'))
            if not written:
                raise RuntimeError("请检查 Pillow 是否安装")
        except (OSError, ValueError, RuntimeError) as exc:
            raise RuntimeError("图片导出失败，琴谱已保存到 %s。%s" % (out_txt, exc)) from exc
        result['png'] = written
        result['steps'].append(('图片', '%d 张' % len(written)))

    result['elapsed_s'] = round(time.monotonic() - t0, 1)
    step("完成")
    return result


def format_report(r):
    """把结果整理成给用户看的一段中文报告。"""
    info = r.get('info') or {}
    if r.get('reverse'):
        lines = [f"已还原 MIDI　{r['out']}", f"还原首曲，共 {info['notes']} 个输入音符"]
        lines.extend(r.get('png', []))
        return '\n'.join(lines)
    st = info.get('stat') or {}
    mel = info.get('melody') or {}
    lines = []

    lines.append('已生成光遇琴谱：' + r['out'])
    lines.append('')
    notes = r.get('notes') or []
    lines.append('源音符 %d → 输出音符 %d' % (info.get('src', 0), len(notes)))
    chords = sum(getattr(n, 'layer', 1) == 2 for n in notes)
    if chords:
        lines.append('旋律 %d 音（1Key）    和弦 %d 音（2Key）' % (len(notes) - chords, chords))
    lines.append('移调 %+d 半音' % info.get('transpose', 0))
    tempo = info.get('tempo')
    if tempo:
        def speed(value):
            return ('%.2f' % value).rstrip('0').rstrip('.')
        initial = speed(tempo['initial'])
        if tempo['forced']:
            lines.append('强制恒速 %s BPM' % initial)
        elif speed(tempo['min']) != speed(tempo['max']):
            lines.append('起始 %s BPM（变速）    速度范围 %s–%s BPM' %
                         (initial, speed(tempo['min']), speed(tempo['max'])))
        else:
            lines.append('MIDI 速度 %s BPM' % initial)
    lines.append('映射：精确 %d / 八度折叠 %d / 半音吸附 %d / 同键合并 %d / 超复音丢弃 %d' % (
        st.get('exact', 0), st.get('octave', 0), st.get('snapped', 0),
        st.get('merged', 0), st.get('dropped', 0)))
    if 'playability' in info:
        lines.append('旋律可弹性 %.1f%%' % info['playability'])
    if 'max_drift_ms' in info:
        lines.append('量化后网格对齐的最大偏差 %d ms' % info['max_drift_ms'])
    if 'unit_ms' in info:
        lines.append('时间网格 %d ms，%s' % (
            info['unit_ms'], '间隔校验通过' if info.get('grid_ok') else '可能不兼容 SkyStudio，建议尝试 --grid 0.25'))
    if st.get('virtual'):
        lines.append('实验性虚音 %d 组' % st['virtual'])
    if mel:
        lines.append('主旋律保留 %d/%d（%.1f%%）' % (
            mel.get('kept', 0), mel.get('total', 0), mel.get('rate', 0)))
    pl = info.get('pitch_level', 0)
    if pl:
        lines.append('定调 pitchLevel = %d（游戏内需把乐器调到该调）' % pl)
    else:
        lines.append('定调 pitchLevel = 0（C 调，游戏默认，直接能弹）')
    v = r.get('verify')
    if v:
        lines.append('格式自检：%s | 音符 %d | 最大复音 %d | 时长 %.1fs' % (
            v.get('encoding', ''), v.get('noteCount', 0),
            v.get('polyphony', 0), v.get('durationMs', 0) / 1000.0))

    pngs = r.get('png') or []
    if pngs:
        if len(pngs) == 1:
            lines.append('图片：' + pngs[0])
        else:
            lines.append('图片：%d 张（%s … %s）' % (
                len(pngs), os.path.basename(pngs[0]), os.path.basename(pngs[-1])))
    elif r.get('png_skipped'):
        lines.append('图片：跳过（没装 Pillow，pip install "muscriptor2sky[image]" 后可导出）')

    if r.get('elapsed_s'):
        lines.append('总耗时 %.1f 秒' % r['elapsed_s'])
    return '\n'.join(lines)
