"""
upload.py - YouTube Data API v3 でショート/ロング動画をアップロード
OAuth2 リフレッシュトークンを使用（ブラウザ不要）
"""
import os
import sys
import json
import argparse
import time
from pathlib import Path

import google.oauth2.credentials
import google.auth.transport.requests
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError


SCOPES = ['https://www.googleapis.com/auth/youtube.upload']
API_SERVICE_NAME = 'youtube'
API_VERSION = 'v3'

# アップロードリトライ設定
MAX_RETRIES = 5
RETRIABLE_STATUS_CODES = {500, 502, 503, 504}


def get_credentials() -> google.oauth2.credentials.Credentials:
    """環境変数からOAuth2クレデンシャルを生成"""
    client_id = os.environ['YOUTUBE_CLIENT_ID']
    client_secret = os.environ['YOUTUBE_CLIENT_SECRET']
    refresh_token = os.environ['YOUTUBE_REFRESH_TOKEN']

    creds = google.oauth2.credentials.Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri='https://oauth2.googleapis.com/token',
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    # アクセストークンをリフレッシュ
    request = google.auth.transport.requests.Request()
    creds.refresh(request)
    return creds


def upload_video(
    video_path: str,
    title: str,
    description: str = '',
    tags: list[str] | None = None,
    category_id: str = '22',  # People & Blogs
    privacy_status: str = 'public',
    is_short: bool = False,
) -> str:
    """
    動画をYouTubeにアップロードする。
    Returns: アップロードされた動画のYouTube video_id
    """
    if not Path(video_path).exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    creds = get_credentials()
    youtube = build(API_SERVICE_NAME, API_VERSION, credentials=creds)

    body = {
        'snippet': {
            'title': title[:100],  # タイトルは100文字以内
            'description': description,
            'tags': tags or ['切り抜き', 'ゲーム', 'ライブ配信'],
            'categoryId': category_id,
            'defaultLanguage': 'ja',
        },
        'status': {
            'privacyStatus': privacy_status,
            'selfDeclaredMadeForKids': False,
        },
    }

    # ショート動画のタグ追加
    if is_short:
        body['snippet']['tags'] = (tags or []) + ['Shorts', '#Shorts']

    media = MediaFileUpload(
        video_path,
        mimetype='video/mp4',
        resumable=True,
        chunksize=1024 * 1024 * 8,  # 8MB chunks
    )

    request = youtube.videos().insert(
        part='snippet,status',
        body=body,
        media_body=media,
    )

    video_id = None
    retry = 0
    while video_id is None:
        try:
            print(f"[INFO] Uploading... (attempt {retry + 1})")
            status, response = request.next_chunk()
            if response is not None:
                if 'id' in response:
                    video_id = response['id']
                    print(f"[INFO] Upload complete! video_id={video_id}")
                    print(f"[INFO] URL: https://www.youtube.com/watch?v={video_id}")
                else:
                    raise RuntimeError(f"Unexpected upload response: {response}")
            elif status:
                progress = int(status.progress() * 100)
                print(f"[INFO] Upload progress: {progress}%")
        except HttpError as e:
            if e.resp.status in RETRIABLE_STATUS_CODES:
                retry += 1
                if retry > MAX_RETRIES:
                    raise
                wait = 2 ** retry
                print(f"[WARN] HTTP {e.resp.status}, retrying in {wait}s...")
                time.sleep(wait)
            else:
                raise
        except Exception as e:
            retry += 1
            if retry > MAX_RETRIES:
                raise
            wait = 2 ** retry
            print(f"[WARN] Upload error: {e}, retrying in {wait}s...")
            time.sleep(wait)

    return video_id


def make_short_title(stream_title: str) -> str:
    base = f"【神回TOP3】{stream_title}【切り抜き】"
    return base[:100]


def make_long_title(year: int, month: int) -> str:
    return f"【月間TOP10】{year}年{month:02d}月 最高に盛り上がった瞬間まとめ"


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('video_path')
    parser.add_argument('--title', required=True)
    parser.add_argument('--description', default='')
    parser.add_argument('--tags', default='', help='カンマ区切りのタグ')
    parser.add_argument('--privacy', default='public', choices=['public', 'unlisted', 'private'])
    parser.add_argument('--short', action='store_true', help='ショート動画フラグ')
    args = parser.parse_args()

    tags = [t.strip() for t in args.tags.split(',') if t.strip()] if args.tags else None

    video_id = upload_video(
        video_path=args.video_path,
        title=args.title,
        description=args.description,
        tags=tags,
        privacy_status=args.privacy,
        is_short=args.short,
    )
    print(f"Uploaded: https://www.youtube.com/watch?v={video_id}")
