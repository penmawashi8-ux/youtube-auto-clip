"""
edit_short.py - ショート動画（縦型9:16, 60秒以内）生成
構成: 第3位(15秒) → 第2位(15秒) → 第1位(20秒)
"""
import os
import sys
import subprocess
import tempfile
import shutil
import argparse
import json
from pathlib import Path

# クリップ設定（rank順: index 0=3位, 1=2位, 2=1位）
CLIP_CONFIGS = [
    {'rank': 3, 'label': '第3位', 'duration': 15},
    {'rank': 2, 'label': '第2位', 'duration': 15},
    {'rank': 1, 'label': '第1位', 'duration': 20},
]

OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920
BGM_VOLUME = -3  # dB
VIDEO_VOLUME_DB = 0  # dB（元音声）


def run_ffmpeg(args: list[str], description: str):
    print(f"[INFO] {description}")
    cmd = ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'warning'] + args
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ERROR] ffmpeg failed ({description}):\n{result.stderr}", file=sys.stderr)
        raise RuntimeError(f"ffmpeg error: {description}")
    return result


def extract_and_resize_clip(
    video_path: str,
    start: float,
    duration: int,
    label: str,
    output_path: str,
):
    """
    指定区間を切り出し、縦型(1080x1920)にリサイズし、テロップを挿入する。
    - 元映像が横型の場合: クロップ+スケール（center crop）
    - テロップ: 画面上部20%付近に大きく表示
    """
    # フォントパスをシステムから取得（Ubuntu/Debian系）
    font_candidates = [
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc',
        '/usr/share/fonts/noto-cjk/NotoSansCJKjp-Bold.otf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ]
    font_path = next((f for f in font_candidates if Path(f).exists()), None)

    # drawtext フィルタ
    if font_path:
        font_arg = f"fontfile='{font_path}'"
    else:
        font_arg = "font='Sans'"

    # テロップ設定（画面上部20%付近, 白文字+黒縁取り）
    text_filter = (
        f"drawtext={font_arg}"
        f":text='{label}'"
        f":fontsize=120"
        f":fontcolor=white"
        f":borderw=8"
        f":bordercolor=black@0.8"
        f":x=(w-text_w)/2"
        f":y=h*0.12"
        f":enable='between(t,0,{duration})'"
    )

    # 縦型クロップ＋スケール: 横動画を9:16に変換
    # まず幅を基準にクロップ: crop=iw:iw*16/9 → scale to 1080x1920
    # 縦動画ならそのままスケール
    crop_scale = (
        f"crop=min(iw\\,ih*9/16):min(ih\\,iw*16/9),"
        f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:force_original_aspect_ratio=disable"
    )

    vf = f"{crop_scale},{text_filter}"

    run_ffmpeg([
        '-ss', str(start),
        '-i', video_path,
        '-t', str(duration),
        '-vf', vf,
        '-c:v', 'libx264',
        '-preset', 'fast',
        '-crf', '23',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-ar', '44100',
        '-ac', '2',
        '-avoid_negative_ts', 'make_zero',
        output_path,
    ], f"Extract+resize clip [{label}] start={start}s dur={duration}s")


def concat_clips(clip_paths: list[str], output_path: str, workdir: str):
    """concat demuxerで複数クリップを結合"""
    list_file = os.path.join(workdir, 'concat_list.txt')
    with open(list_file, 'w') as f:
        for p in clip_paths:
            f.write(f"file '{p}'\n")

    run_ffmpeg([
        '-f', 'concat',
        '-safe', '0',
        '-i', list_file,
        '-c', 'copy',
        output_path,
    ], "Concat clips")


def mix_bgm(video_path: str, bgm_path: str, output_path: str, total_duration: int):
    """BGMをループして動画音声と-3dBでミックス"""
    # BGMを動画長にループしてボリューム調整後ミックス
    # amix で映像音声とBGMをミックス
    audio_filter = (
        f"[0:a]volume=1.0[va];"
        f"[1:a]volume={10 ** (BGM_VOLUME / 20):.4f},aloop=loop=-1:size=2e+09[bgm];"
        f"[va][bgm]amix=inputs=2:duration=first:dropout_transition=0[outa]"
    )

    run_ffmpeg([
        '-i', video_path,
        '-stream_loop', '-1',
        '-i', bgm_path,
        '-t', str(total_duration),
        '-filter_complex', audio_filter,
        '-map', '0:v',
        '-map', '[outa]',
        '-c:v', 'copy',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-shortest',
        output_path,
    ], "Mix BGM")


def build_short(
    video_path: str,
    segments: list[dict],
    bgm_path: str,
    output_path: str,
) -> str:
    """
    segments: score.pyのget_top_segmentsの結果（rank 1,2,3を使用）
    Returns: output_path
    """
    workdir = tempfile.mkdtemp(prefix='short_edit_')
    try:
        # rank順にsegmentsを整理（rank=1,2,3）
        seg_by_rank = {s['rank']: s for s in segments}

        clip_paths = []
        for cfg in CLIP_CONFIGS:
            rank = cfg['rank']
            seg = seg_by_rank.get(rank)
            if seg is None:
                # フォールバック: スコア順でそのインデックスを使用
                sorted_segs = sorted(segments, key=lambda x: x['score'], reverse=True)
                idx = CLIP_CONFIGS.index(cfg)
                seg = sorted_segs[min(idx, len(sorted_segs) - 1)]

            clip_out = os.path.join(workdir, f"clip_rank{rank}.mp4")
            extract_and_resize_clip(
                video_path=video_path,
                start=seg['start'],
                duration=cfg['duration'],
                label=cfg['label'],
                output_path=clip_out,
            )
            clip_paths.append(clip_out)

        # 結合
        concat_out = os.path.join(workdir, 'concat.mp4')
        concat_clips(clip_paths, concat_out, workdir)

        total_duration = sum(c['duration'] for c in CLIP_CONFIGS)  # = 50秒

        # BGMをミックス
        if bgm_path and Path(bgm_path).exists():
            mix_bgm(concat_out, bgm_path, output_path, total_duration)
        else:
            print("[WARN] BGM file not found, skipping BGM mix")
            shutil.copy2(concat_out, output_path)

        print(f"[INFO] Short video saved: {output_path}")
        return output_path

    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('video_path', help='ダウンロード済み動画パス')
    parser.add_argument('segments_json', help='score.pyの出力JSON（ファイルパスまたはJSON文字列）')
    parser.add_argument('--bgm', default='assets/bgm.mp3')
    parser.add_argument('--output', default='/tmp/short_output.mp4')
    args = parser.parse_args()

    # segments_jsonはファイルパスかJSON文字列
    if Path(args.segments_json).exists():
        with open(args.segments_json) as f:
            segments = json.load(f)
    else:
        segments = json.loads(args.segments_json)

    build_short(args.video_path, segments, args.bgm, args.output)
