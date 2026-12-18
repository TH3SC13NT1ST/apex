# Deployment and recovery

## Today (local)

- Windows Task Scheduler task **"APEX record live Kalshi prices"** runs `scripts\record_live.cmd`
  daily at 7:00 AM Central (and catches up after the laptop was off). That runs the whole pipeline:
  record, ETF prices, ingest, settle, paper trades, research, health checks, export.
- Log: `logs\record_live.log`. Every run also lands on the dashboard's System page.
- View the dashboard: `scripts\serve_dashboard.cmd` (http://localhost:4173).
- Phone access without hosting: not possible from the laptop alone; use the cloud setup below.

## Cloud setup (recommended: $0, no card)

`.github/workflows/daily.yml` is a copy of the daily job that runs on GitHub's servers at
11:00 UTC and publishes the site to GitHub Pages. It is **off** until these steps are done.

1. Create a **private** GitHub repo, e.g. `TH3SC13NT1ST/apex-data`.
2. Move the laptop's data into it, so laptop and cloud share one history:
   ```powershell
   cd C:\Users\morga\code\apex\data
   git init -b main
   "apex.db`n*.tmp" | Out-File -Encoding utf8 .gitignore
   git add -A; git commit -m "Initial data"
   git remote add origin https://github.com/TH3SC13NT1ST/apex-data.git
   git push -u origin main
   ```
3. Create a fine-grained personal access token with **Contents: read and write** on `apex-data` only.
4. In the `apex` repo settings:
   - Secrets: `APEX_DATA_TOKEN` (the token), `APEX_SITE_PASSPHRASE` (a long passphrase you'll type on each device once).
   - Variables: `APEX_DATA_REPO` = `TH3SC13NT1ST/apex-data`, `APEX_CLOUD_ENABLED` = `true`.
   - Pages: Source = GitHub Actions.
5. Run the workflow once by hand (Actions, "daily research pipeline", Run workflow).

The workflow refuses to publish if `APEX_SITE_PASSPHRASE` is missing, so data can't go out
unencrypted by accident. Kalshi's public API needs no key, so no trading credential exists anywhere.

**Security model.** The page itself is public, but its data files are AES-256-GCM ciphertext.
The key comes from your passphrase (PBKDF2-SHA256, 600,000 rounds) and is derived in your browser;
the passphrase never leaves the device. "Remember on this device" keeps the derived key in that
browser's local storage. Anyone without the passphrase sees only the lock screen. Pick a passphrase
of 5+ random words: the ciphertext can be attacked offline, so its strength is the protection.

**Cost.** Public-repo Actions minutes are free. The private data repo's checkout uses no minutes of
its own; the job runs in the public repo. GitHub Pages is free. Nothing here is billed.

## Recovery

- **Laptop off for days:** the cloud job keeps collecting. Back on the laptop, `git -C data pull`
  then `python src\pipeline.py --rebuild` merges everything.
- **Laptop lost:** clone `apex` and `apex-data` (into `apex\data`), install, run the pipeline: the
  database is rebuilt from raw files and `data\state\` (paper trades, experiment history, run log).
- **Both machines ran:** quotes are keyed by ticker and time, so copies collapse to one; if both
  opened the same paper position, the earlier one is kept.
- **A run failed:** the step, error and time show on the System page; cloud failures also email you.
  Missed days are flagged automatically.

## Optional phone notifications

Set `APEX_NTFY_TOPIC` (a long random name) and subscribe to it in the free ntfy iPhone app to get
pushes for failures and missed collections (`APEX_NTFY_INFO=1` adds trades and experiment results).
This sends notification text to ntfy.sh, a third-party service, so it is off by default.

## Stopping everything

- Laptop: `Unregister-ScheduledTask -TaskName "APEX record live Kalshi prices"`
- Cloud: set `APEX_CLOUD_ENABLED` to `false`, or disable the workflow.
