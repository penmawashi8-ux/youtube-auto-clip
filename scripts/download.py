"""
download.py - yt-dlp による動画・チャットリプレイのダウンロード
"""
import os
import sys
import subprocess
import json
from pathlib import Path


def download_video_and_chat(video_id: str, output_dir: str) -> dict:
    """
    動画（最高画質）とチャットリプレイをダウンロードする。
    Returns:
        {
            'video_path': str,       # ダウンロードした動画ファイルパス
            'chat_path': str | None, # チャットリプレイJSONLファイルパス
        }
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    url = f'https://www.youtube.com/watch?v={video_id}'
    video_template = str(out / f'{video_id}.%(ext)s')

    # 動画ダウンロード（最高画質、mp4優先）
    print(f"[INFO] Downloading video: {video_id}")
    video_cmd = [
        'yt-dlp',
        '--format', 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best',
        '--merge-output-format', 'mp4',
        '--output', video_template,
        '--no-playlist',
        '--retries', '5',
        '--fragment-retries', '5',
        url,
    ]
    result = subprocess.run(video_cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ERROR] Video download failed:\n{result.stderr}", file=sys.stderr)
        raise RuntimeError(f"yt-dlp failed for {video_id}")

    # ダウンロードされたファイルを探す
    video_path = None
    for ext in ('mp4', 'mkv', 'webm'):
        candidate = out / f'{video_id}.{ext}'
        if candidate.exists():
            video_path = str(candidate)
            break
    if video_path is None:
        # yt-dlpが出力したファイルを検索
        files = list(out.glob(f'{video_id}.*'))
        video_files = [f for f in files if f.suffix.lower() in ('.mp4', '.mkv', '.webm')]
        if video_files:
            video_path = str(video_files[0])
        else:
            raise FileNotFoundError(f"Downloaded video not found for {video_id}")

    print(f"[INFO] Video saved: {video_path}")

    # チャットリプレイダウンロード
    chat_path = str(out / f'{video_id}.live_chat.json')
    print(f"[INFO] Downloading chat replay: {video_id}")
    chat_cmd = [
        'yt-dlp',
        '--skip-download',
        '--write-subs',
        '--write-auto-subs',
        '--sub-langs', 'live_chat',
        '--output', str(out / f'{video_id}.%(ext)s'),
        '--no-playlist',
        url,
    ]
    chat_result = subprocess.run(chat_cmd, capture_output=True, text=True)
    if chat_result.returncode != 0:
        print(f"[WARN] Chat download failed (non-fatal): {chat_result.stderr}", file=sys.stderr)
        chat_path = None
    else:
        # live_chat.jsonが生成されているか確認
        chat_files = list(out.glob(f'{video_id}*.live_chat.json'))
        if chat_files:
            chat_path = str(chat_files[0])
            print(f"[INFO] Chat saved: {chat_path}")
        else:
            print(f"[WARN] Chat file not found after download (live chat may be unavailable)")
            chat_path = None

    return {
        'video_path': video_path,
        'chat_path': chat_path,
    }


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('video_id')
    parser.add_argument('--output-dir', default='/tmp/downloads')
    args = parser.parse_args()

    result = download_video_and_chat(args.video_id, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
