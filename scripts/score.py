"""
score.py - チャットリプレイから盛り上がりスコアを算出してtop Nシーンを返す
"""
import json
import sys
from pathlib import Path


WINDOW_SEC = 30        # スライディングウィンドウ幅（秒）
SUPERCHAT_MULTIPLIER = 3.0  # スパチャ検知時のスコア倍率


def parse_chat_events(chat_path: str) -> list[dict]:
    """
    yt-dlpのlive_chat.jsonを解析してイベントリストを返す。
    各イベント: {'time_sec': float, 'is_superchat': bool}
    """
    events = []
    path = Path(chat_path)
    if not path.exists():
        print(f"[WARN] Chat file not found: {chat_path}", file=sys.stderr)
        return events

    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            # yt-dlpのlive_chat.json形式
            # replayChatItemAction -> actions -> addChatItemAction -> item
            actions = obj.get('replayChatItemAction', {}).get('actions', [])
            # videoOffsetTimeMsec は replayChatItemAction 直下
            offset_ms_str = obj.get('replayChatItemAction', {}).get('videoOffsetTimeMsec')
            if offset_ms_str is None:
                continue
            try:
                time_sec = int(offset_ms_str) / 1000.0
            except (ValueError, TypeError):
                continue

            is_superchat = False
            for action in actions:
                item = action.get('addChatItemAction', {}).get('item', {})
                # スパチャ判定: liveChatPaidMessageRenderer または liveChatPaidStickerRenderer
                if 'liveChatPaidMessageRenderer' in item or 'liveChatPaidStickerRenderer' in item:
                    is_superchat = True
                    break

            events.append({'time_sec': time_sec, 'is_superchat': is_superchat})

    events.sort(key=lambda e: e['time_sec'])
    print(f"[INFO] Parsed {len(events)} chat events")
    return events


def calc_window_scores(events: list[dict], video_duration_sec: float) -> list[dict]:
    """
    30秒スライディングウィンドウでスコアを計算する。
    スパチャは3倍加算。
    Returns list of {'start': float, 'score': float}
    """
    if not events:
        return []

    step = 1.0  # 1秒刻みでスキャン
    scores = []
    t = 0.0
    right = 0  # events内のポインタ（ウィンドウ右端）

    while t <= video_duration_sec - WINDOW_SEC:
        window_end = t + WINDOW_SEC
        score = 0.0
        for ev in events:
            if ev['time_sec'] < t:
                continue
            if ev['time_sec'] >= window_end:
                break
            score += SUPERCHAT_MULTIPLIER if ev['is_superchat'] else 1.0

        scores.append({'start': t, 'score': score})
        t += step

    return scores


def get_top_segments(
    events: list[dict],
    video_duration_sec: float,
    top_n: int = 10,
    segment_durations: list[int] | None = None,
    min_gap_sec: float = 60.0,
) -> list[dict]:
    """
    盛り上がりスコア上位 top_n シーンを重複なしで返す。
    segment_durations: 各ランクのクリップ長（秒）。Noneなら全て20秒。
    min_gap_sec: 同一配信内でシーンが近すぎる場合は除外する最小間隔（秒）

    Returns list of:
    {
        'rank': int,       # 1始まり（1=最高スコア）
        'start': float,    # 開始時刻（秒）
        'duration': int,   # クリップ長（秒）
        'score': float,    # スコア
    }
    """
    if segment_durations is None:
        segment_durations = [20] * top_n

    scores = calc_window_scores(events, video_duration_sec)
    if not scores:
        # チャットが取れなかった場合は等間隔フォールバック
        print("[WARN] No scores computed; using equal-interval fallback")
        interval = video_duration_sec / (top_n + 1)
        return [
            {
                'rank': i + 1,
                'start': round(interval * (i + 1), 1),
                'duration': segment_durations[i] if i < len(segment_durations) else 20,
                'score': 0.0,
            }
            for i in range(top_n)
        ]

    # スコア降順でソート
    sorted_scores = sorted(scores, key=lambda x: x['score'], reverse=True)

    selected = []
    for entry in sorted_scores:
        if len(selected) >= top_n:
            break
        start = entry['start']
        # 既選択シーンと近すぎないかチェック
        too_close = any(abs(start - s['start']) < min_gap_sec for s in selected)
        if too_close:
            continue
        # 動画末尾をはみ出さないか
        dur_idx = len(selected)
        dur = segment_durations[dur_idx] if dur_idx < len(segment_durations) else 20
        if start + dur > video_duration_sec:
            continue
        selected.append({'start': start, 'score': entry['score'], 'duration': dur})

    # ランク付け（スコア降順 = rank 1 が最高）
    result = []
    for rank, seg in enumerate(selected, start=1):
        result.append({
            'rank': rank,
            'start': round(seg['start'], 1),
            'duration': seg['duration'],
            'score': seg['score'],
        })

    return result


def get_video_duration(video_path: str) -> float:
    """ffprobeで動画の長さを取得"""
    import subprocess
    cmd = [
        'ffprobe', '-v', 'quiet', '-print_format', 'json',
        '-show_format', video_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr}")
    info = json.loads(result.stdout)
    return float(info['format']['duration'])


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('chat_path')
    parser.add_argument('video_path')
    parser.add_argument('--top-n', type=int, default=10)
    args = parser.parse_args()

    duration = get_video_duration(args.video_path)
    events = parse_chat_events(args.chat_path)
    segments = get_top_segments(events, duration, top_n=args.top_n)
    print(json.dumps(segments, ensure_ascii=False, indent=2))
