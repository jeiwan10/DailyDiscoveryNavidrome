# Daily Discovery

基于 Navidrome（Subsonic API）、ListenBrainz CF 推荐、`yadal` 以及可选 Nextcloud `occ` 扫描的自动化音乐发现与 TIDAL 下载门户。

## 功能说明
- 按 50/50 比例轮换三个 `Daily Discovery` 播放列表（本地曲库 + ListenBrainz / MusicBrainz / TIDAL 新曲）。
- 支持歌手上限（`MAX_PER_ARTIST`）、去重与防封控节奏（随机休眠、分批暂停、上限与熔断）。
- 处理反馈：将 `DailyDiscovery` 中已收藏曲目移至 `Various`，超过 `RETENTION_DAYS` 的未收藏曲目自动清理。
- 通过 `mb_prefetch.py` 与 systemd timer 在后台预热 MusicBrainz 缓存。
- 提供 FastAPI 网页端（`web_panel.py` + `index.html`），支持实时日志、扫描、三套 `yadal` 配置（`config_single`、`config_album`、`config`）及 ZIP 打包。

## 启动前准备
1. 确保 **Navidrome**（或其他 Subsonic 兼容服务器）已安装、运行并可访问。
2. 注册 **ListenBrainz** 账号（按需准备 Token）。
3. 如需 HTTPS 访问，请配置带 Basic Auth 的反向代理（如 **Nginx**）。
4. 确保服务用户（默认 `www-data`）对音乐目录具备读写权限。

## 安装脚本参数
- `sudo ./install.sh` — 完整交互式安装。
- `sudo ./install.sh --check` — 仅检查（dry-run），不修改文件。
- `sudo ./install.sh --update` — 更新脚本、界面与服务单元，保留 `.env`、会话、状态与缓存。
- `sudo ./install.sh --reconfigure` — 重新配置环境变量、防封控、清理策略、模板与 Nginx。
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — 切换全局语言、准备 UTF-8 系统区域设置并重启服务。

## `.env` 变量说明
- `UI_LANG`、`LANG`、`LC_ALL` — 日志/界面语言与系统 UTF-8 区域设置。
- `NAVIDROME_URL`、`ND_USER`、`ND_PASS` — Subsonic API 地址与凭据。
- `LISTENBRAINZ_USER`、`LISTENBRAINZ_TOKEN` — ListenBrainz 用户名与可选 Token。
- `MB_USER_AGENT` — ListenBrainz/MusicBrainz 要求的联系信息 User-Agent（仅保存在本地 `.env`）。
- `WEB_USER`、`WEB_PASS`、`WEB_PORT` — 面板认证与本地端口（同步至 `/etc/nginx/.htpasswd_discovery`）。
- `YADAL_BIN`、`YADAL_CMD_TEMPLATE`、`TIDAL_SESSION_FILES`、`TIDAL_COUNTRY` — `yadal` 路径、命令模板、多会话轮换与地区。
- `NEXTCLOUD_ENABLED`、`NEXTCLOUD_OCC_CMD`、`NEXTCLOUD_USER` — `occ files:scan` 开关与命令。
- `MUSIC_ROOT`、`DISCOVERY_DIR`、`VARIOUS_DIR`、`VARIOUS_ALBUMS_DIR` — 音乐目录。
- `MAX_DOWNLOADS_PER_RUN`、`YADAL_MAX_FAILURES`、`YADAL_DELAY_*`、`YADAL_BATCH_*`、`CRON_SLEEP_MAX_SEC` — 防封控参数。
- `RETENTION_DAYS`、`MB_RETRY_DELAY_MINUTES` — 保留天数与 503 退避时间。

## 服务、路径、诊断与 Nginx

- 服务：`discovery-web.service`、`discovery-mb-prefetch.service`、`discovery-mb-prefetch.timer`。
- 诊断：`sudo bash install.sh --check`、`sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run`。
- 路径：`/opt/daily_discovery`（`root:root`）、`logs/` 与 `.env`（服务用户）、`/etc/nginx/.htpasswd_discovery`。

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

## 资源与致谢
- `yadal` 作者 **tomkoid**（Codeberg）：https://codeberg.org/tomkoid/yadal — 感谢作者提供的工具与文档。
- Navidrome：https://www.navidrome.org/ | ListenBrainz：https://listenbrainz.org/ | MusicBrainz：https://musicbrainz.org/ | Nextcloud：https://nextcloud.com/

## 免责声明
- **Vibe Coding 声明：** 本项目大量借助 AI 生成与拼装，请在生产环境前仔细审查脚本、权限与 Nginx 配置。
- **合规提示：** 从 TIDAL 下载内容可能违反服务条款或版权法规，使用后果由用户自行承担。
