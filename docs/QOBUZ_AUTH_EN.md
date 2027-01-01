# How to Obtain Your Qobuz ID and `user_auth_token`

> **Important Security & Terms Notice:** Your `user_auth_token` grants full access to your Qobuz session. Never share it with anyone. Direct email/password API login (`user/login`) was retired by Qobuz in favor of OAuth + reCAPTCHA, and no open public PKCE `client_id` is available for self-hosted apps. Using third-party clients may violate Qobuz's Terms of Service — consider using a separate account where possible.

---

## Step-by-Step Instructions (Browser DevTools)

### Chrome / Edge / Brave / Chromium / Opera
1. Open **`https://play.qobuz.com/`** in your browser and sign in to your account.
2. Press **`F12`** (or `Ctrl+Shift+I` / `Cmd+Option+I`) to open Developer Tools.
3. Open the **Network** tab and select **Fetch/XHR** (reload the page or click any track/album if empty).
4. Click any request sent to **`www.qobuz.com/api.json/0.2/...`** and open **Headers → Request Headers**:
   - Copy **`X-App-Id`** and paste it into **Qobuz ID (`X-App-Id` / `user.id`)**.
   - Copy **`X-User-Auth-Token`** and paste it into **`user_auth_token`**.
5. Click **Save & Verify**.

> **Technical note:** `X-App-Id` is technically the Qobuz web player's application ID (`app_id`), not the account's internal `user.id`. Because the Qobuz API validates the session by `user_auth_token` and returns the real `user.id` automatically, entering `X-App-Id` works cleanly for login, search, and downloads. If you prefer your numeric account ID, you can alternatively copy `user.id` from the JSON response of `user/login` on `play.qobuz.com/login`.

### Firefox
1. Open **`https://play.qobuz.com/`** and sign in.
2. Press **`F12`** and switch to the **Network** tab (filter: **XHR**).
3. Click any API request to `www.qobuz.com/api.json/0.2/...` → **Headers → Request Headers**.
4. Copy **`X-App-Id`** and **`X-User-Auth-Token`**, paste them into Daily Discovery, and click **Save & Verify**.

---

## Optional `app_id` / `secrets`
In most cases you can leave **Optional: custom app_id / secrets** empty — `streamrip` handles defaults automatically. If Qobuz rejects requests with an app credential error, paste the same **`X-App-Id`** value into `app_id` (and custom `secrets` if required).

---

## Quality & Fallback Policy
- **Max audio quality (`1..4`):**
  - `4` *(default)*: Hi-Res FLAC (24-bit / up to 192 kHz)
  - `3`: Hi-Res FLAC (24-bit / up to 96 kHz)
  - `2`: CD Lossless FLAC (16-bit / 44.1 kHz)
  - `1`: MP3 320 kbps
- **Automatic fallback down to CD Lossless (16/44.1):** If you select `4` or `3` and a track is available only in `24/96` or `16/44.1`, it downloads automatically without prompting.
- **Lossy fallback (`auto` / `yes` / `no`):**
  - `auto` *(default)*: scheduled playlist runs download best available without prompting; manual UI downloads ask before saving lossy (MP3 320).
  - `yes`: never asks; allows MP3 320 fallback.
  - `no`: strictly skips non-lossless tracks (verified via `ffprobe`).
- **Encryption:** Stored per user (`u3enc:` / HKDF-SHA256) in `state/users/id_<uid>/qobuz_auth.enc` and passed only inside an ephemeral `/dev/shm` `config.toml` (`--no-db`, never exposed in `/proc/<pid>/cmdline`).
