"""
edit_long.py - 月間TOP10ロング動画生成
10位→1位のカウントダウン形式
"""
import os
import sys
import subprocess
import tempfile
import shutil
import argparse
import json
from pathlib import Path

OUTPUT_WIDTH = 1920
OUTPUT_HEIGHT = 1080
CLIP_DURATION = 30   # 各クリップ秒数（TOP10なので1クリップ30秒→計5分）
BGM_VOLUME_DB = -6   # ロングはBGMを少し下げる


def run_ffmpeg(args: list[str], description: str):
    print(f"[INFO] {description}")
    cmd = ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'warning'] + args
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ERROR] ffmpeg failed ({description}):\n{result.stderr}", file=sys.stderr)
        raise RuntimeError(f"ffmpeg error: {description}")
    return result


def get_video_duration(video_path: str) -> float:
    cmd = [
        'ffprobe', '-v', 'quiet', '-print_format', 'json',
        '-show_format', video_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(result.stdout)
    return float(info['format']['duration'])


def extract_clip_with_label(
    video_path: str,
    start: float,
    duration: int,
    rank_label: str,  # e.g. "第10位"
    output_path: str,
):
    """クリップ抽出・1920x1080リサイズ・テロップ挿入"""
    font_candidates = [
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc',
        '/usr/share/fonts/noto-cjk/NotoSansCJKjp-Bold.otf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ]
    font_path = next((f for f in font_candidates if Path(f).exists()), None)
    font_arg = f"fontfile='{font_path}'" if font_path else "font='Sans'"

    # テロップ（左上に表示）
    text_filter = (
        f"drawtext={font_arg}"
        f":text='{rank_label}'"
        f":fontsize=80"
        f":fontcolor=white"
        f":borderw=6"
        f":bordercolor=black@0.9"
        f":x=60"
        f":y=60"
        f":enable='between(t,0,5)'"  # 最初の5秒だけ表示
    )

    # 横型1920x1080にスケール（letterbox対応）
    scale_filter = (
        f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:(ow-iw)/2:(oh-ih)/2:black"
    )

    vf = f"{scale_filter},{text_filter}"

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
    ], f"Extract clip {rank_label} start={start}s")


def concat_clips(clip_paths: list[str], output_path: str, workdir: str):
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
    ], "Concat all clips")


def mix_bgm(video_path: str, bgm_path: str, output_path: str, total_duration: int):
    audio_filter = (
        f"[0:a]volume=1.0[va];"
        f"[1:a]volume={10 ** (BGM_VOLUME_DB / 20):.4f},aloop=loop=-1:size=2e+09[bgm];"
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
    ], "Mix BGM for long video")


def build_long(
    monthly_data: list[dict],
    bgm_path: str,
    output_path: str,
    workdir_base: str | None = None,
) -> str:
    """
    monthly_data: 月間TOP10のリスト（スコア降順、rank=1が最高）
    各要素: {
        'rank': int,
        'video_id': str,
        'video_path': str,   # ローカルパス
        'title': str,
        'start': float,
        'duration': int,
        'score': float,
    }
    10位→1位（降順に並べ直してカウントダウン）
    """
    workdir = tempfile.mkdtemp(prefix='long_edit_', dir=workdir_base)
    try:
        # rank降順（10→1）にソート
        sorted_data = sorted(monthly_data, key=lambda x: x['rank'], reverse=True)

        clip_paths = []
        for item in sorted_data:
            rank = item['rank']
            rank_label = f'第{rank}位'
            video_path = item['video_path']
            start = item['start']
            duration = item.get('duration', CLIP_DURATION)

            clip_out = os.path.join(workdir, f'clip_rank{rank:02d}.mp4')
            extract_clip_with_label(
                video_path=video_path,
                start=start,
                duration=duration,
                rank_label=rank_label,
                output_path=clip_out,
            )
            clip_paths.append(clip_out)

        # 結合
        concat_out = os.path.join(workdir, 'concat.mp4')
        concat_clips(clip_paths, concat_out, workdir)

        total_duration = sum(item.get('duration', CLIP_DURATION) for item in monthly_data)

        # BGMミックス
        if bgm_path and Path(bgm_path).exists():
            mix_bgm(concat_out, bgm_path, output_path, total_duration)
        else:
            print("[WARN] BGM not found, skipping BGM mix")
            shutil.copy2(concat_out, output_path)

        print(f"[INFO] Long video saved: {output_path}")
        return output_path

    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('monthly_data_json', help='月間TOP10データJSONファイルパス')
    parser.add_argument('--bgm', default='assets/bgm.mp3')
    parser.add_argument('--output', default='/tmp/long_output.mp4')
    args = parser.parse_args()

    with open(args.monthly_data_json, encoding='utf-8') as f:
        data = json.load(f)

    build_long(data, args.bgm, args.output)
