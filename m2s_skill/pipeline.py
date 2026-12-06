# -*- coding: utf-8 -*-
"""
一条龙编排：链接/音频 -> 音频 -> MIDI -> 光遇琴谱
================================================

四个阶段：

  1. 取音频    链接 -> yt-dlp（优先纯音频流，不需要 ffmpeg）
  2. 转谱      音频 -> muscriptor API -> MIDI
  3. 转琴谱    MIDI -> muscriptor2sky -> SkyStudio .txt（默认 C 调）
  4. 报告      整理成用户能看懂的一段话

关于 ffmpeg
-----------
不是所有平台都需要它：

  · B站/YouTube 有纯音频流 -> 直接下 m4a，全程不碰 ffmpeg
  · 小红书/抖音 只有视频流 -> 必须 ffmpeg 抽音轨

所以这里不把 ffmpeg 当硬性前置条件，而是在真正需要时才要求。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

from . import fetch as F
from . import ffmpeg as FF
from . import transcribe as T


def _find_muscriptor2sky():
    """定位 muscriptor2sky 包。优先已安装，其次找兄弟仓库。"""
    try:
        import muscriptor2sky  # noqa: F401
        return True
    except Exception:
        pass

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for cand in (
        os.path.join(os.path.dirname(here), 'muscriptor2sky-github'),
        os.path.join(os.path.dirname(here), 'muscriptor2sky'),
    ):
        if os.path.isdir(os.path.join(cand, 'muscriptor2sky')):
            sys.path.insert(0, cand)
            return True
    return False


def midi_to_sheet(midi_path, out_txt, name=None, author=None, transcribed=None,
                  pitch_level=0, max_poly=0, grid=0.25, want_preview=False):
    """MIDI -> SkyStudio 琴谱。默认 C 调（pitchLevel=0）。

    want_preview=False 时不算简谱预览 —— 用户没要求就别做多余的事。
    """
    if not _find_muscriptor2sky():
        raise RuntimeError(
            "没有找到 muscriptor2sky。\n"
            "装一下：pip install muscriptor2sky\n"
            "或者把 muscriptor2sky 仓库放在同级目录。"
        )

    import types
    from muscriptor2sky.core import (
        read_midi, midi_to_sky, write_sky, preview, skyr_parse,
    )

    args = types.SimpleNamespace(
        input=midi_path, out=out_txt,
        name=name or os.path.splitext(os.path.basename(midi_path))[0],
        author=author or '',
        arranged=None,
        transcribed=transcribed,
        bpm=None,
        bits_per_page=16,
        pitch_level=int(pitch_level or 0),
        virtual_notes=False,
        encoding='utf-16',
        root=60,
        transpose='auto',
        grid=grid,
        max_poly=max_poly,
        verify=True,
        ppq=480,
        note_len=0.25,
        no_preview=True,
    )

    m = read_midi(midi_path)
    notes, info = midi_to_sky(m, args)
    if not notes:
        raise RuntimeError("转出来没有任何音符（" + str(info.get("error", "")) + "）")
    write_sky(out_txt, notes, args, info)

    verify = None
    try:
        verify = skyr_parse(out_txt)
    except Exception:
        pass

    out = {
        'notes': notes,
        'info': info,
        'verify': verify,
        'out': out_txt,
    }
    if want_preview:
        out['preview'] = preview(notes)
    return out


def sheet_to_png(txt_path, out_png=None, mode='keys', light=False, max_rows=8,
                 scale=2.0, title=None):
    """琴谱 txt -> 图片。没装 Pillow 就返回 None，不影响主流程。"""
    if not _find_muscriptor2sky():
        return None
    try:
        from muscriptor2sky.render import RenderOptions, read_sky, save_sheet
    except Exception:
        return None

    songs = read_sky(txt_path)
    opts = RenderOptions(mode=mode, light=light, max_rows=max_rows,
                         scale=scale, title=title)
    out_png = out_png or (os.path.splitext(txt_path)[0] + '.png')
    try:
        return save_sheet(songs, opts, out_png)
    except RuntimeError:
        # Pillow 没装。这是可选能力，不该让整条流程失败。
        return None


def run(source, out_dir=None, name=None, author=None, transcribed=None,
        pitch_level=0, max_poly=0, grid=0.25, instruments=None,
        work_dir=None, on_step=None, on_progress=None, on_log=None,
        png=False, png_mode='keys', png_light=False, png_max_rows=8,
        preview=False):
    """跑完整流程。

    默认只产出一样东西：SkyStudio 琴谱 .txt。
    简谱预览和图片都是**按需**的，用户没开口就不做。

    参数
    ----
    source : str  视频链接 / 音频文件 / 视频文件 / MIDI 文件
    out_dir: str  输出目录（默认当前目录）
    instruments : list  只保留这些乐器，如 ['acoustic_piano']
    png : bool    是否额外导出图片（默认 False）
    preview : bool  是否计算简谱预览（默认 False）
    """
    t0 = time.time()
    out_dir = os.path.abspath(out_dir or os.getcwd())
    os.makedirs(out_dir, exist_ok=True)
    tmp = work_dir or tempfile.mkdtemp(prefix='m2s-skill-')
    os.makedirs(tmp, exist_ok=True)

    def step(msg):
        if on_step:
            on_step(msg)

    result = {'steps': [], 'work_dir': tmp}

    src = (source or '').strip()
    if not src:
        raise RuntimeError("没有给我任何链接或文件")

    ext = os.path.splitext(src)[1].lower()
    is_midi_input = ext in ('.mid', '.midi') and os.path.isfile(src)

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
        midi_path = os.path.join(tmp, base + '.mid')
        with open(midi_path, 'wb') as f:
            f.write(midi_bytes)
        result['midi'] = midi_path
        result['transcribe_meta'] = meta
        result['steps'].append(('转谱', '%d 字节 MIDI' % len(midi_bytes)))

    # ---------- 阶段 3：MIDI -> 琴谱 ----------
    step("正在转换成光遇 15 键琴谱…")
    if not name:
        name = os.path.splitext(os.path.basename(midi_path))[0]
    out_txt = os.path.join(out_dir, name + '.txt')
    sheet = midi_to_sheet(
        midi_path, out_txt, name=name, author=author, transcribed=transcribed,
        pitch_level=pitch_level, max_poly=max_poly, grid=grid,
        want_preview=preview,
    )
    result.update(sheet)
    result['midi'] = midi_path
    result['steps'].append(('琴谱', os.path.basename(out_txt)))

    # ---------- 阶段 4（可选）：琴谱 -> 图片 ----------
    if png:
        step("正在导出图片…")
        written = sheet_to_png(out_txt, mode=png_mode, light=png_light,
                               max_rows=png_max_rows, title=name)
        if written:
            result['png'] = written
            result['steps'].append(('图片', '%d 张' % len(written)))
        else:
            result['png_skipped'] = True

    result['elapsed_s'] = round(time.time() - t0, 1)
    step("完成")
    return result


def format_report(r):
    """把结果整理成给用户看的一段中文报告。"""
    info = r.get('info') or {}
    st = info.get('stat') or {}
    mel = info.get('melody') or {}
    lines = []

    lines.append('已生成光遇琴谱：' + r['out'])
    lines.append('')
    lines.append('源音符 %d → 输出音符 %d' % (info.get('src', 0), len(r.get('notes') or [])))
    lines.append('移调 %+d 半音    bpm %.1f' % (info.get('transpose', 0), info.get('bpm', 0)))
    lines.append('映射：精确 %d / 八度折叠 %d / 半音吸附 %d / 同键合并 %d / 超复音丢弃 %d' % (
        st.get('exact', 0), st.get('octave', 0), st.get('snapped', 0),
        st.get('merged', 0), st.get('dropped', 0)))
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
