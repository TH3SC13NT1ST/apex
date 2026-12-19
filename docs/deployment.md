# Running, remote access and recovery

## Today (local)

- Windows Task Scheduler task **"APEX record live Kalshi prices"** runs `scripts\record_live.cmd`
  daily at 7:00 AM Central. That runs the whole pipeline: record, ETF prices, ingest, settle,
  paper trades, research, health checks, export. Log: `logs\record_live.log`.
- The task wakes the laptop from sleep at 7:00 when it is plugged in (Windows allows wake timers on
  AC power only, so on battery it waits). If the run is still missed, the task **"APEX catch up missed
  run"** runs `scripts\catch_up.cmd` two minutes after you sign in, which runs the job only if no run
  has happened since 7:00 AM that day. A missed run also shows as a warning on the Operations page.
- The task **"APEX release-window recording"** runs `src\release_watch.py` every 5 minutes. When a
  CPI, jobs or Fed market closes within 2 hours, it saves that event's full bid/ask quotes to
  `data\raw\release_windows\` (about 1 MB per release); otherwise it exits at once. It is research
  data only: it never trades, and paper trading stays on the 7:00 AM check. Log: `logs\release_watch.log`.
  It runs only while the laptop is awake (it does not wake it).
- The task **"APEX dashboard server"** starts `src\serve.py` at sign-in with no window, so the
  dashboard (and the Tailscale address) is up whenever you're signed in.
- **Open the dashboard:** double-click `scripts\serve_dashboard.cmd`, or run it from a terminal. It
  opens http://localhost:8765. If APEX is already running it just opens the browser, so it never
  fights over the port the way `vite preview` did.
- `src\serve.py` is the local server. It listens on 127.0.0.1 only, reads the newest data on every
  request, refuses unknown Host headers, and runs a manual refresh only for requests made on the laptop
  itself (header-checked, one at a time, at most every 10 minutes, logged to `logs\manual_refresh.log`).

## Remote access (phone, other computers): options with a real login

The old plan (GitHub Pages with passphrase-encrypted data) is **dropped**: a passphrase typed into a
public page isn't real authentication. `.github/workflows/daily.yml` no longer publishes anything.
Nothing below is set up yet; each needs your go-ahead.

| Option | Login | Cost | Laptop must be on? | Public URL? | Notes |
|---|---|---|---|---|---|
| **A. Tailscale + `tailscale serve`** (recommended) | Your Google/Microsoft/GitHub/Apple account via Tailscale, plus device enrollment | $0 on the Personal plan (non-commercial, up to 6 users) | Yes | No: reachable only from your own devices | Simplest and most private. Works on iPhone with the Tailscale app. |
| B. Cloudflare Tunnel + Cloudflare Access | Email one-time code or Google login, enforced by Cloudflare before traffic reaches the laptop | $0 for under 50 users, but Cloudflare asks for a payment method at sign-up; needs a domain you own (about $10/yr) | Yes | Yes, but every request must pass Access | Use if you want to open it from any browser without installing an app. |
| C. Static copy on Cloudflare Pages + Access | Same as B | Same as B | No | Yes, behind Access | Collection would run in GitHub Actions instead of the laptop. Most work, and research data leaves the laptop. |

Not suitable: GitHub Pages (a private Pages site needs GitHub Enterprise), Vercel/Netlify password
protection (paid add-ons), and any frontend-only passphrase. Prices checked December 2026; confirm on
tailscale.com/pricing and cloudflare.com/plans before signing up.

### Option A step by step (about 15 minutes)

1. Create a free Tailscale account at tailscale.com (sign in with Google, Microsoft, GitHub or Apple).
2. Install Tailscale on the laptop and sign in. Install the Tailscale app on the iPhone and sign in with
   the same account.
3. In the Tailscale admin console, DNS page: turn on **MagicDNS** and **HTTPS certificates**.
4. With APEX running (`scripts\serve_dashboard.cmd`), in a terminal on the laptop:
   ```powershell
   tailscale serve --bg 8765
   ```
   It prints an address like `https://laptop-name.tailnet-name.ts.net`. Tell APEX to accept that host
   name, and (recommended) which Tailscale logins may read it:
   ```powershell
   setx APEX_ALLOWED_HOSTS "laptop-name.tailnet-name.ts.net"
   setx APEX_ALLOWED_USERS "you@gmail.com"
   ```
   Then close and restart `serve_dashboard.cmd`.
5. On the iPhone, open that address in Safari, then Share > **Add to Home Screen**. It opens full-screen
   like an app. Opened offline, it shows the last data it loaded, labelled with its age.

**What this protects:** only devices signed in to your tailnet can reach the laptop at all; the site
is never on the public internet (`serve`, not `funnel`). The "Collect now" button stays laptop-only
even over Tailscale. **Limits:** the laptop must be on, awake and running the server; when it sleeps
the phone can't load new data. Free plan terms: non-commercial use.

To undo: `tailscale serve reset`, and `setx APEX_ALLOWED_HOSTS ""`.

## Cloud backup of the collection (optional, $0, publishes nothing)

`.github/workflows/daily.yml` repeats the daily job on GitHub's servers at 11:00 UTC and commits the
raw files into a **private** data repository, so collection continues while the laptop is off. It is
off until set up:

1. Create a **private** repo, e.g. `TH3SC13NT1ST/apex-data`, and push the laptop's `data` folder to it:
   ```powershell
   cd C:\Users\morga\code\apex\data
   git init -b main
   "apex.db`n*.tmp`n.pipeline.lock" | Out-File -Encoding utf8 .gitignore
   git add -A; git commit -m "Initial data"
   git remote add origin https://github.com/TH3SC13NT1ST/apex-data.git
   git push -u origin main
   ```
   This also gives you an off-laptop backup; the Operations page shows its last commit.
2. Create a fine-grained token with **Contents: read and write** on `apex-data` only.
3. In the `apex` repo settings: secret `APEX_DATA_TOKEN`; variables `APEX_DATA_REPO` =
   `TH3SC13NT1ST/apex-data` and `APEX_CLOUD_ENABLED` = `true`.

Public-repo Actions minutes are free; nothing here is billed. Back on the laptop,
`git -C data pull` then `python src\pipeline.py --rebuild` merges the cloud runs.

## Recovery

- **Laptop lost:** clone `apex` and `apex-data` (into `apex\data`), install, run the pipeline. The
  database is rebuilt from raw files and `data\state\` (paper ledger, experiment history, run log).
- **Both machines ran:** quotes are keyed by ticker and time, so copies collapse to one; if both opened
  the same paper position, the earlier one is kept.
- **A run failed:** the step, error and time show on the Operations page. Missed days are flagged.
- **Two runs at once:** `data\.pipeline.lock` makes the second one skip (exit code 3). A lock older
  than 30 minutes is treated as stale and taken over.

## Optional phone notifications

Set `APEX_NTFY_TOPIC` (a long random name) and subscribe to it in the free ntfy iPhone app to get
pushes for failures and missed collections (`APEX_NTFY_INFO=1` adds trades and experiment results).
This sends notification text to ntfy.sh, a third-party service, so it is off by default.

## Stopping everything

- Laptop: `Unregister-ScheduledTask -TaskName "APEX record live Kalshi prices"` (likewise
  "APEX catch up missed run", "APEX dashboard server" and "APEX release-window recording")
- Cloud: set `APEX_CLOUD_ENABLED` to `false`, or disable the workflow.
- Remote access: `tailscale serve reset`.
