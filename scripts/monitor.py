"""
monitor.py - 配信終了チェック・切り抜き禁止フィルタ
"""
import os
import json
import sys
from googleapiclient.discovery import build
from datetime import datetime, timedelta, timezone


RESTRICTION_KEYWORDS = ['切り抜き禁止', '転載禁止', 'clip禁止', 'CLIP禁止']


def is_clip_restricted(description: str) -> str | None:
    """切り抜き禁止キーワードが含まれていればそのキーワードを返す、なければNone"""
    desc_lower = description.lower()
    for kw in RESTRICTION_KEYWORDS:
        if kw.lower() in desc_lower:
            return kw
    return None


def get_recently_ended_streams(api_key: str, channel_id: str, hours_back: int = 13) -> list[dict]:
    """
    指定チャンネルの直近 hours_back 時間以内に終了した配信一覧を返す。
    切り抜き禁止の配信はスキップしてログに出力する。
    """
    youtube = build('youtube', 'v3', developerKey=api_key)

    # アップロードプレイリストIDを取得
    ch_res = youtube.channels().list(
        part='contentDetails',
        id=channel_id
    ).execute()
    if not ch_res.get('items'):
        print(f"[WARN] Channel not found: {channel_id}", file=sys.stderr)
        return []

    uploads_id = ch_res['items'][0]['contentDetails']['relatedPlaylists']['uploads']

    # 最新動画を取得（最大20件）
    pl_res = youtube.playlistItems().list(
        part='contentDetails',
        playlistId=uploads_id,
        maxResults=20
    ).execute()
    video_ids = [item['contentDetails']['videoId'] for item in pl_res.get('items', [])]
    if not video_ids:
        return []

    # 動画詳細を取得
    vids_res = youtube.videos().list(
        part='snippet,liveStreamingDetails',
        id=','.join(video_ids)
    ).execute()

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back)
    results = []

    for video in vids_res.get('items', []):
        vid_id = video['id']
        snippet = video['snippet']
        live = video.get('liveStreamingDetails', {})

        # 完了した配信のみ対象
        if snippet.get('liveBroadcastContent') != 'none':
            continue
        if 'actualEndTime' not in live:
            continue

        end_time_str = live['actualEndTime']
        end_time = datetime.fromisoformat(end_time_str.replace('Z', '+00:00'))
        if end_time < cutoff:
            continue

        # 切り抜き禁止チェック
        description = snippet.get('description', '')
        forbidden_kw = is_clip_restricted(description)
        if forbidden_kw:
            print(
                f"[SKIP] video_id={vid_id} title=\"{snippet['title']}\" "
                f"reason=切り抜き禁止キーワード検出: \"{forbidden_kw}\""
            )
            continue

        results.append({
            'video_id': vid_id,
            'title': snippet['title'],
            'description': description,
            'actual_start_time': live.get('actualStartTime', ''),
            'actual_end_time': end_time_str,
        })
        print(f"[OK] video_id={vid_id} title=\"{snippet['title']}\" ended={end_time_str}")

    return results


if __name__ == '__main__':
    api_key = os.environ['YOUTUBE_API_KEY']
    channel_id = os.environ['TARGET_CHANNEL_ID']
    streams = get_recently_ended_streams(api_key, channel_id)
    print(json.dumps(streams, ensure_ascii=False, indent=2))
