# Daily Discovery

Navidrome（Subsonic API）、ListenBrainz の CF 推薦、`yadal`、および任意の Nextcloud `occ` スキャンを組み合わせた自動音楽ディスカバリー＆TIDALダウンロードポータルです。

## 主な機能
- 3つの `Daily Discovery` プレイリスト（`Daily Discovery 1–3`）をローカル楽曲 50% / 新規取得 50% でローテーション更新します。
- アーティスト上限（`MAX_PER_ARTIST`）、重複排除、アンチBAN制御（待機、バッチ休止、上限、サーキットブレーカー）に対応します。
- フィードバック処理：`DailyDiscovery` のお気に入りを `Various` へ移動し、未登録曲は `RETENTION_DAYS` 経過後に削除します。
- `mb_prefetch.py` と systemd timer で MusicBrainz キャッシュを事前取得します。
- FastAPI Web UI（`web_panel.py` + `index.html`）でライブログ、スキャン、3つの `yadal` 設定（`config_single` / `config_album` / `config`）、ZIP 出力を提供します。

## 事前準備
1. **Navidrome**（または Subsonic 互換サーバー）を起動し、API に到達できるようにします。
2. **ListenBrainz** アカウント（必要に応じてトークン）を用意します。
3. HTTPS 公開する場合は Basic 認証付きのリバースプロキシ（**Nginx** など）を用意します。
4. 音楽ディレクトリに対する実行ユーザー（既定 `www-data`）の権限を確認します。

## インストーラーのモード
- `sudo ./install.sh` — 対話型の完全インストール。
- `sudo ./install.sh --check` — 変更なしのドライラン確認。
- `sudo ./install.sh --update` — `.env`・セッション・状態・キャッシュを維持したままコードとユニットを更新。
- `sudo ./install.sh --reconfigure` — 変数、アンチBAN、保持期間、テンプレート、Nginx を再設定。
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — グローバル言語切替、UTF-8 ロケール準備、サービス再起動。

## `.env` の項目
- `UI_LANG` / `LANG` / `LC_ALL` — ログ・UI 言語および UTF-8 システムロケール。
- `NAVIDROME_URL` / `ND_USER` / `ND_PASS` — Subsonic API の URL と認証情報。
- `LISTENBRAINZ_USER` / `LISTENBRAINZ_TOKEN` — ListenBrainz ユーザー名と任意トークン。
- `MB_USER_AGENT` — ListenBrainz/MusicBrainz 要件の連絡先付き User-Agent（ローカル `.env` のみ）。
- `WEB_USER` / `WEB_PASS` / `WEB_PORT` — Web パネル認証と待受ポート（`/etc/nginx/.htpasswd_discovery` と連動）。
- `YADAL_BIN` / `YADAL_CMD_TEMPLATE` / `TIDAL_SESSION_FILES` / `TIDAL_COUNTRY` — `yadal` バイナリ、コマンド、セッションローテーション、国コード。
- `NEXTCLOUD_ENABLED` / `NEXTCLOUD_OCC_CMD` / `NEXTCLOUD_USER` — `occ files:scan` の有効化とコマンド。
- `MUSIC_ROOT` / `DISCOVERY_DIR` / `VARIOUS_DIR` / `VARIOUS_ALBUMS_DIR` — 音楽フォルダ群。
- `MAX_DOWNLOADS_PER_RUN` / `YADAL_MAX_FAILURES` / `YADAL_DELAY_*` / `YADAL_BATCH_*` / `CRON_SLEEP_MAX_SEC` — アンチBAN設定。
- `RETENTION_DAYS` / `MB_RETRY_DELAY_MINUTES` — 保持日数と 503 時の待機時間。

## サービス・配置・診断・Nginx

- サービス：`discovery-web.service`、`discovery-mb-prefetch.service`、`discovery-mb-prefetch.timer`。
- 診断：`sudo bash install.sh --check`、`sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run`。
- 配置：`/opt/daily_discovery`（`root:root`）、`logs/` と `.env`（サービスユーザー）、`/etc/nginx/.htpasswd_discovery`。

```bash
sudo systemctl restart discovery-web.service
sudo systemctl start discovery-mb-prefetch.service
```

```nginx
location ^~ /run/updatedailydiscovery/ {
    auth_basic "Restricted";
    auth_basic_user_file /etc/nginx/.htpasswd_discovery;
    proxy_pass http://127.0.0.1:8765/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
    proxy_buffering off;
}
location = /run/updatedailydiscovery { return 301 /run/updatedailydiscovery/; }
```

## リソースと謝辞
- `yadal`（作者 **tomkoid** / Codeberg）：https://codeberg.org/tomkoid/yadal — ツールとドキュメントに感謝します。
- Navidrome: https://www.navidrome.org/ | ListenBrainz: https://listenbrainz.org/ | MusicBrainz: https://musicbrainz.org/ | Nextcloud: https://nextcloud.com/

## 免責事項
- **バイブコーディング注記：** 本プロジェクトの多くは AI 支援で構築されています。本番適用前にスクリプト、権限、Nginx 設定を確認してください。
- **法的注意：** TIDAL からのダウンロードは利用規約や著作権法に抵触する場合があります。利用はすべて自己責任です。
