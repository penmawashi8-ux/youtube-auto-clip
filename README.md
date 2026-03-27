# YouTube 切り抜き自動化システム

GitHub Actions + Python + ffmpeg による完全無料の切り抜き自動生成・投稿システムです。

## 機能概要

| 機能 | 詳細 |
|------|------|
| **ショート自動生成** | 配信終了ごとに盛り上がりTOP3を縦型60秒ショートに編集して自動投稿 |
| **月間ロング自動生成** | 月末に月間TOP10シーンをカウントダウン形式で結合して自動投稿 |
| **盛り上がり検知** | チャットリプレイの30秒ウィンドウ集計 + スパチャ3倍スコア |
| **切り抜き禁止フィルタ** | 概要欄のキーワード検知で自動スキップ |

---

## セットアップ手順

### 1. リポジトリをフォーク / クローン

```bash
git clone https://github.com/your-username/youtube-auto-clip.git
cd youtube-auto-clip
```

### 2. BGMファイルを配置

`assets/bgm.mp3` に使用したいBGMを配置してください。
著作権フリーのBGMを用意することを推奨します（例: 魔王魂、DOVA-SYNDROME）。

> **注意**: `assets/bgm.mp3` はプレースホルダー（空ファイル）です。
> BGMなしで実行する場合はそのままでも動作します（サイレントBGMが自動生成されます）。

```bash
cp /your/bgm.mp3 assets/bgm.mp3
git add assets/bgm.mp3
git commit -m "add bgm"
git push
```

### 3. YouTube API の設定

#### 3-1. Google Cloud Console でプロジェクト作成

1. Google Cloud Console にアクセス
2. 新しいプロジェクトを作成
3. 「APIとサービス」→「ライブラリ」で **YouTube Data API v3** を有効化

#### 3-2. APIキー作成（読み取り用）

1. 「APIとサービス」→「認証情報」→「認証情報を作成」→「APIキー」
2. 作成されたAPIキーをコピー → GitHub Secrets の `YOUTUBE_API_KEY` に設定

#### 3-3. OAuth2 クライアントID作成（アップロード用）

1. 「認証情報を作成」→「OAuthクライアントID」
2. アプリケーションの種類: **デスクトップアプリ**
3. クライアントID・クライアントシークレットをコピー

#### 3-4. リフレッシュトークンの取得

ローカルで一度だけ実行してリフレッシュトークンを取得します：

```bash
pip install google-auth-oauthlib

python - << 'EOF'
from google_auth_oauthlib.flow import InstalledAppFlow

CLIENT_ID = "YOUR_CLIENT_ID"
CLIENT_SECRET = "YOUR_CLIENT_SECRET"

flow = InstalledAppFlow.from_client_config(
    {
        "installed": {
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    },
    scopes=["https://www.googleapis.com/auth/youtube.upload"],
)
creds = flow.run_local_server(port=0)
print("REFRESH_TOKEN:", creds.refresh_token)
EOF
```

ブラウザで認証後、表示された `REFRESH_TOKEN` を GitHub Secrets の `YOUTUBE_REFRESH_TOKEN` に設定します。

---

### 4. TARGET_CHANNEL_ID の調べ方

#### 方法A: YouTube Studio から確認

1. YouTube Studio にログイン
2. 左メニュー「設定」→「チャンネル」→「詳細設定」
3. 「チャンネルID」欄に表示されている `UC` から始まる文字列がチャンネルIDです

#### 方法B: チャンネルページのURLから確認

チャンネルURLが `https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxx` の形式なら `UC` 以降がIDです。

`@ハンドル名` 形式の場合：
1. チャンネルページを開く
2. ページのソースを表示（Ctrl+U）
3. `"externalId":"UC` で検索
4. `UC` から始まる24文字がチャンネルIDです

---

### 5. GitHub Secrets の設定

リポジトリの「Settings」→「Secrets and variables」→「Actions」で以下を設定：

| Secret名 | 内容 |
|----------|------|
| `YOUTUBE_API_KEY` | YouTube Data API v3 のAPIキー |
| `YOUTUBE_CLIENT_ID` | OAuthクライアントID |
| `YOUTUBE_CLIENT_SECRET` | OAuthクライアントシークレット |
| `YOUTUBE_REFRESH_TOKEN` | 手順3-4で取得したリフレッシュトークン |
| `TARGET_CHANNEL_ID` | 監視対象チャンネルのID（`UC` から始まる） |

---

## ファイル構成

```
.
├── .github/workflows/
│   ├── daily.yml          # 毎日0時・12時(JST)に配信終了チェック → ショート生成・投稿
│   └── monthly.yml        # 毎月1日0時(JST)に月間TOP10生成・投稿
├── scripts/
│   ├── monitor.py         # 配信終了チェック・切り抜き禁止フィルタ
│   ├── download.py        # yt-dlp による動画・チャット取得
│   ├── score.py           # 盛り上がりスコア算出
│   ├── edit_short.py      # ショート動画生成（9:16, 60秒以内）
│   ├── edit_long.py       # ロング動画生成（月間TOP10カウントダウン）
│   └── upload.py          # YouTube アップロード
├── scores/
│   └── {yyyy-mm}/
│       └── {video_id}.json  # 配信ごとのスコアデータ
├── assets/
│   └── bgm.mp3            # BGM（要差し替え）
└── requirements.txt
```

---

## 動作仕様

### ショート動画（フォーマットA）

- **解像度**: 1080×1920（縦型9:16）
- **構成**: 第3位(15秒) → 第2位(15秒) → 第1位(20秒) = 計50秒
- **テロップ**: 各クリップ冒頭に「第○位」（白文字・黒縁、画面上部）
- **BGM**: `assets/bgm.mp3` をループ（映像音声に-3dBミックス）
- **タイトル**: `【神回TOP3】{配信タイトル}【切り抜き】`

### ロング動画（フォーマットB）

- **解像度**: 1920×1080（横型16:9）
- **構成**: 第10位→第1位のカウントダウン（各クリップ30秒）
- **テロップ**: 各クリップ冒頭5秒に「第○位」（左上表示）
- **BGM**: `assets/bgm.mp3` をループ（映像音声に-6dBミックス）
- **タイトル**: `【月間TOP10】{yyyy}年{mm}月 最高に盛り上がった瞬間まとめ`

### 盛り上がり検知アルゴリズム

1. チャットリプレイを30秒スライディングウィンドウでコメント数集計
2. スパチャ（Super Chat / Super Sticker）は3倍スコア加算
3. 近接シーン（60秒以内）の重複排除
4. チャットが取得できない場合は等間隔フォールバック

### 切り抜き禁止チェック

概要欄に以下のキーワードが含まれる配信は処理をスキップします：

- `切り抜き禁止`
- `転載禁止`
- `clip禁止`
- `CLIP禁止`

スキップ時はActionsログに理由が出力されます。

---

## スコアデータ形式

`scores/{yyyy-mm}/{video_id}.json`:

```json
{
  "video_id": "xxxxxxxxxxx",
  "title": "【雑談配信】〇〇やってみた！",
  "processed_at": "2024-03-15T03:00:00+00:00",
  "actual_end_time": "2024-03-14T17:30:00Z",
  "top_segments": [
    {
      "rank": 1,
      "start": 3612.0,
      "duration": 20,
      "score": 245.0
    }
  ]
}
```

---

## 手動実行

workflow_dispatch で手動トリガーできます：

- **daily.yml**: Actions タブ → "Daily Short Clip Generation" → "Run workflow"
- **monthly.yml**: "Monthly Long Clip Generation" → "Run workflow" → 対象年月を入力（例: `2024-03`）

---

## GitHub Actions 無料枠について

- パブリックリポジトリは無制限、プライベートは月2,000分
- daily.yml 1回の目安: 動画1本あたり約15〜30分（ダウンロード+編集+アップロード）
- monthly.yml 1回の目安: 約60〜90分

---

## よくある問題

**アップロードが失敗する**
- `YOUTUBE_REFRESH_TOKEN` の期限切れ → 手順3-4を再実行
- YouTube APIのクォータ超過（1日10,000ユニット）→ 翌日自動リトライ

**チャットリプレイが取得できない**
- アーカイブ無効な配信・メンバー限定配信は取得不可 → 等間隔フォールバックが自動適用

**フォントが適用されない**
- GitHub Actions の Ubuntu で `fonts-noto-cjk` が自動インストールされます
- ローカル環境では `sudo apt-get install -y fonts-noto-cjk` を実行
