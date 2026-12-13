# Keep RoleTrail checking for jobs

Use **Windows Task Scheduler** if your PC stays awake and signed in. For checks while the laptop is asleep, use [one private Linux host without Docker](monitor-no-docker.md) or Docker Compose with persistent local storage. Keep Vercel for the hosted web app. This worker maintains its own local SQLite history and cannot sync it to a separate Vercel database.

Choose one launcher. Stop any foreground monitor, overlapping `jobfinder.watch` schedules and duplicate alert senders before switching. The first successful check of a new board establishes a silent baseline. Later checks detect additions at the configured interval, subject to network delays and provider cooldowns. The default monitor never submits an application. Read [optional background work](monitor-no-docker.md#optional-background-work) before enabling any additional services.

## Choose how to receive alerts

Start from the project root. Leave `JF_HOSTED` unset. For phone alerts, start a private chat with your alert bot and set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in the private `.env` on the worker host. Use your own positive numeric chat ID and a dedicated delivery bot. Never paste secrets into commands or task arguments. The monitor needs no ICA credential.

**If you need the numeric ID**, create a personal bot with [BotFather](https://t.me/BotFather), open your new bot and press Start. Save just its token first. After Windows setup or the Docker build, run the appropriate command below in an interactive terminal. Send the displayed one-time phrase privately to that bot and press Enter. Copy the returned ID into the same hidden settings file. Keep both values private.

* Windows uses `.\.venv\Scripts\python.exe -m jobfinder.monitor chat-id`.
* Docker uses `roletrail_worker run --rm monitor chat-id` after defining the helper below.

This optional command reads recent bot updates once. It only prints the matching private ID. Use a dedicated bot without a webhook or competing inbox reader. Skip this step if you already know your own private ID.

On Windows, saved connector settings for that user and checkout take precedence. Docker has a separate home directory and reads the mounted `.env`. Keep only worker settings there on a dedicated host.

* `check` validates the selected configuration offline. Confirm **telegram** appears in the output if you want phone alerts. **Preview** is valid and saves matches without messaging you. Later enabling delivery can send eligible queued matches.
* To require Telegram and catch missing settings before launch, put `{"delivery":"telegram"}` in `private/monitor.json` or add the field to your existing settings. By default the worker chooses automatically. Use `{"delivery":"preview"}` to keep alerts off even with credentials.
* For optional local Studio drafts, save your verified résumé text in `private/priority-master.txt`. The worker can prepare a draft from complete job descriptions for your review. A summary or an incomplete listing still needs the full posting.
* `test-alert` sends a real test message. Use it only after confirming the recipient. Check the phone itself for arrival.

## Windows at sign-in

Extract the monitor ZIP to a short, private path such as `C:\RoleTrail`. Open PowerShell in the folder containing `jf.py` and use Python 3.13. Run `.\setup.ps1` on a fresh checkout. Open **Start RoleTrail.cmd** to launch the local dashboard. For a simple foreground trial, open **Start Monitor.cmd** after setup and leave its window open. Close the foreground monitor before installing the scheduled task. Save settings as above. In Windows PowerShell, inspect the offline check and planned task before starting it.

```powershell
.\.venv\Scripts\python.exe -m jobfinder.monitor check
.\tools\install-monitor.ps1 -WhatIf
```

If you want a real delivery test, run `.\.venv\Scripts\python.exe -m jobfinder.monitor test-alert`. To start polling now and at future sign-ins, run the installer without switches.

```powershell
.\tools\install-monitor.ps1
.\tools\install-monitor.ps1 -Status
.\.venv\Scripts\python.exe -m jobfinder.monitor status
```

The task uses the current user, checkout and virtual environment. One long-running process handles the polling schedule. The task ignores overlapping triggers and retries a failed process up to ten times at two-minute intervals. A second installation while running leaves the task alone. Sleep, shutdown and signing out interrupt monitoring.

| To do this | Run in PowerShell |
| --- | --- |
| Pause and disable future starts | `.\tools\install-monitor.ps1 -Stop` |
| Enable and resume after a pause | `.\tools\install-monitor.ps1 -Start` |
| Check the worker heartbeat | `.\.venv\Scripts\python.exe -m jobfinder.monitor health` and inspect `$LASTEXITCODE` |
| Remove the task before moving the checkout | `.\tools\install-monitor.ps1 -Remove` |

Stop the task before changing settings. Wait for it to exit before starting again. Removal leaves your databases and résumé files in place.

## Linux with Docker Compose

Use Docker Engine with Compose v2, local disk and an ordinary account that owns the checkout. Make sure Docker starts after reboot. These commands assume standard Linux Docker UID mapping. The image runs with your nonzero UID and GID. The worker opens no inbound ports.

Keep the repository's `data/` directory, including `data/targets/ats_map.json`, in place. The bind mount replaces the image's copy. Start with a complete checkout and prepare the required mounts without overwriting any settings.

```sh
umask 077
mkdir -p private master
test -e .env || touch .env
test -e jobfinder.yml || touch jobfinder.yml
chmod 600 .env jobfinder.yml
test -r data/targets/ats_map.json && test -w data && echo "Storage ready"
```

If you don't see `Storage ready`, restore the tracked board registry or fix ownership before continuing. An empty `jobfinder.yml` uses the default profile. Edit `.env` and any private settings locally. Define this helper in each new shell from the checkout. Only the UID, GID and crawler build flag are used for the build. The application reads credentials at runtime.

```sh
export ROLETRAIL_UID="$(id -u)" ROLETRAIL_GID="$(id -g)"
roletrail_worker() {
  docker compose --env-file /dev/null -f compose.worker.yaml "$@"
}
```

For supported employer boards, use the default build. To add approved static HTML pages, follow the [career page guide](crawl-pages.md) for `private/crawl-pages.json` and run `export CRAWLER=1` before each build. This installs Crawl4AI and Protego without downloading a browser. Keep the crawler off for direct boards alone.

```sh
roletrail_worker build monitor
```

If you need the chat ID, run `roletrail_worker run --rm monitor chat-id` now, then save it in the private settings file. Validate the final configuration.

```sh
roletrail_worker run --rm monitor check
```

Review the delivery mode and sources first. To send a real test message, run `roletrail_worker run --rm monitor test-alert`. Then start the continuous process.

```sh
roletrail_worker up -d monitor
roletrail_worker ps
roletrail_worker exec monitor python -m jobfinder.monitor status
```

| To do this | Run with the helper |
| --- | --- |
| Inspect recent errors | `roletrail_worker logs --tail 40 monitor` |
| Check the heartbeat | `roletrail_worker exec monitor python -m jobfinder.monitor health` |
| Pause or resume unchanged settings | `roletrail_worker stop monitor` or `roletrail_worker start monitor` |
| Apply settings after stopping and rechecking | `roletrail_worker up -d --force-recreate monitor` |
| Remove the container and keep the local files | `roletrail_worker down` |

After changing code or dependencies, rebuild the image, rerun `check` and recreate the container. Recreate after editing `.env` or `jobfinder.yml` so an editor's file replacement is picked up. Keep logs and status output private.

## Review server drafts from your Windows browser

The employer link in Telegram opens independently of the dashboard. For the matching draft, access the dashboard on the same host and checkout as the worker. A separate Windows installation reads its own empty database. Leave its monitor in preview mode or stopped.

If you already have private SSH access to your own Linux host, open a session there. In the same checkout as Docker, as the owner of the mounted data, install the local dashboard dependencies once with Python 3.13 and run the loopback server.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python jf.py serve
```

From a second terminal on Windows, stop any local server occupying port 8765. Replace `your-account@your-server` with the SSH destination you control. Keep both sessions open while reviewing.

```powershell
ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 your-account@your-server
```

Open [Priority monitor](http://127.0.0.1:8765/monitor) to review the server's matches, drafts and employer links. Leave the dashboard bound to loopback. The local app has no separate login. Closing the SSH sessions ends dashboard access while the Docker monitor continues.

## Check the results and recover

The heartbeat check returns zero for a running worker with a fresh heartbeat. Check last successful polls, delivery mode, pending alerts and errors separately in `status`. Docker restarts an exited worker unless manually stopped. An unhealthy but still running process needs investigation and a manual restart. With the local dashboard running from this same checkout, open [Monitor](http://127.0.0.1:8765/monitor). The worker itself serves no UI.

An interrupted Telegram send can leave an **uncertain** receipt. Stop the worker and inspect the chat first. On Linux, run `roletrail_worker run --rm monitor uncertain`. On Windows, use `.\.venv\Scripts\python.exe -m jobfinder.monitor uncertain`. Replace `uncertain` with `resolve BOARD IDENT accepted` using the exact board and ID from the list if the message arrived. Use `resolve BOARD IDENT unsent` only if you know the message never arrived. Otherwise leave it held. Then resume the worker.

For a backup or move, stop all writers including the local dashboard. Securely copy `data/`, `private/`, `master/`, `jobfinder.yml` and `.env` together. Preserve the databases to keep previous detections, alerts and drafts. Reconfigure any machine-specific connector settings on the destination. Keep the old worker stopped before starting the new one.
