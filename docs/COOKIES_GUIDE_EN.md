# How to Export `cookies.txt` for `yt-dlp` (Bandcamp / SoundCloud / YouTube)

> **Privacy & Security Warning:** `cookies.txt` contains active session tokens for your accounts. Do **not** upload cookies from your primary **Google Account** (Gmail / Drive) unless strictly necessary (for example, if YouTube blocks your VPS IP with a bot check — prefer a secondary/disposable account or a proxy).

---

## 1. When You Need Cookies vs. When You Don't

- **Public tracks & videos:** Work **without** any cookies.
- **Bandcamp (`bandcamp.com`):** Unlocks downloading albums you **purchased** in your Bandcamp Fan Collection in full lossless FLAC/WAV/ALAC.
- **SoundCloud (`soundcloud.com`):** Unlocks `256 kbps AAC` on Go+ eligible tracks (`hq`) and artist-enabled original downloads.
- **YouTube / YT Music (`youtube.com` / `music.youtube.com`):** Usually **not needed** (YouTube Music has no lossless tier; free quality is ~140–160 kbps Opus vs 256 kbps AAC with Premium). Only use if YouTube requests sign-in from your VPS IP.

---

## 2. Exporting `cookies.txt` in Your Browser

### Chrome / Edge / Brave / Chromium
1. Install an open-source Netscape cookie exporter such as **Get cookies.txt LOCALLY** (make sure it runs strictly offline with no telemetry).
2. Open the target website (**`https://bandcamp.com`**, **`https://soundcloud.com`**, or **`https://www.youtube.com`**) and sign in.
3. Click the extension icon while on that tab and choose **Export** (`cookies.txt`).
4. Delete the temporary `cookies.txt` from your PC Downloads folder immediately after uploading it to Daily Discovery.

### Firefox
1. Install **cookies.txt** (by Lennon Hill) or **Export Cookies**.
2. Visit the target site while signed in, export **Current site** (or All) to `cookies.txt`.
3. Upload the file in **Downloaders Auth -> yt-dlp** and delete the copy from your PC.

---

## 3. How Daily Discovery Stores & Merges Cookies

- **Separate encrypted vaults per service:** Cookies are stored in independent `u3enc:` (HKDF-SHA256) encrypted files:
  - `state/users/id_<uid>/ytdlp_cookies_bandcamp.enc`
  - `state/users/id_<uid>/ytdlp_cookies_soundcloud.enc`
  - `state/users/id_<uid>/ytdlp_cookies_youtube.enc`
- **Non-overwriting merge:** Uploading a Bandcamp `cookies.txt` and then a SoundCloud `cookies.txt` **keeps both** intact. Even if you upload a combined file with **Auto (by domain)** selected, the server splits entries by domain and merges keys `(domain, path, name)` without erasing other services.
- **Least-privilege execution:** During a Bandcamp download, **only** Bandcamp cookies are decrypted into `/dev/shm` RAM (SoundCloud and YouTube cookies are never touched).
