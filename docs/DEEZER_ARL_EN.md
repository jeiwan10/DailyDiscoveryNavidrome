# How to Obtain Your Deezer `arl` Cookie

> **Important Security & Terms Notice:** Your `arl` cookie acts as a master session key granting full access to your Deezer account. Never share it with anyone. Using third-party clients may violate Deezer's Terms of Service — consider using a separate account where possible.

---

## Step-by-Step Instructions

### Chrome / Edge / Brave / Opera
1. Open **`https://www.deezer.com/`** in your browser and sign in to your account.
2. Press **`F12`** (or `Ctrl+Shift+I` / `Cmd+Option+I`) to open Developer Tools.
3. Open the **Application** tab at the top (click `>>` if hidden).
4. In the left sidebar expand **Storage -> Cookies** and click **`https://www.deezer.com`**.
5. Locate the cookie named **`arl`** in the list (~192-character hexadecimal string).
6. Double-click its **Value**, copy it (`Ctrl+C`), paste it into **Downloaders Auth -> Deezer** in Daily Discovery, and click **Save & Verify**.

### Firefox
1. Open **`https://www.deezer.com/`** and sign in.
2. Press **`F12`** (or `Shift+F9` to jump straight to Storage).
3. Go to the **Storage** tab -> **Cookies** -> **`https://www.deezer.com`**.
4. Find **`arl`**, copy its **Value**, and paste it into Daily Discovery.

---

## Notes & Troubleshooting
- **Encryption:** Daily Discovery encrypts your `arl` per user (`u3enc:` / HKDF-SHA256) in `state/users/id_<uid>/deezer_arl.enc` and passes it only inside an ephemeral `/dev/shm` `config.toml` (`--no-db`, never exposed in `/proc/<pid>/cmdline`).
- **Expiration:** If you click **Log Out** on deezer.com or change your Deezer password, the `arl` becomes invalid and must be updated here.
- **Audio Quality:** A paid Deezer subscription (Premium / Duo / Family / HiFi) unlocks **FLAC 16-bit / 44.1 kHz**. Free accounts are capped at lossy quality.
