> For continuous alerts, follow [the monitor guide](continuous-monitor.md) and [worker setup](monitor-hosting.md). Skip the standalone watch commands below when the monitor owns your schedule. The pilot commands describe the older manual workflow.

## Windows setup

**Use a personal Windows computer for the pilot.** It has the widest collection, the priority watcher, local résumé files and the browser assistant. Vercel is useful later for access from a phone. A sleeping computer stops checking boards.

1. **Start fresh.** Install [Python 3.13](https://www.python.org/downloads/windows/) with the launcher. Extract the audited ZIP to a short, private, writable path such as `C:\RoleTrail`. Keep this separate from any older installation. The audited files are local to this build. Downloading the current upstream main branch will omit the pilot fixes.
2. **Launch.** Double-click **Start RoleTrail.cmd** in the folder with `jf.py`. Allow the first dependency installation. Keep the server open. Visit [Home](http://127.0.0.1:8765/) and [Search preferences](http://127.0.0.1:8765/profile). The local server has no login. Keep it on `127.0.0.1`.
3. **Set preferences.** Start with Bengaluru, Bangalore, India and Remote. Add Software Engineer, SDE, Backend Engineer, Platform Engineer, Forward Deployed Engineer, Applied AI Engineer, AI Agents Engineer, Agentic AI Engineer, LLM Engineer and GenAI Developer. Keep the QA, SDET and testing exclusions. Use your actual professional start date and skills you can demonstrate. Existing saved title lists are preserved. Review them after an upgrade.
4. **Find today's jobs.** Select **Scan sources**. Check the success and failure counts before interpreting an empty shortlist. Inspect [For you](http://127.0.0.1:8765/jobs), [All jobs](http://127.0.0.1:8765/jobs?view=all) and Job markets. Schedules controls the broader refresh. The priority watcher runs separately.
5. **Create the private master.** Open PowerShell in the folder containing `jf.py` and run the commands below. Save your real, verified résumé as UTF-8 plain text. Keep names, roles and dates on their own lines. Start each achievement on a separate line with a hyphen and a space. Keep the file under 45,000 characters. A missing master allows job capture without an automatic draft.

```powershell
New-Item -ItemType Directory -Force .\private | Out-Null
notepad .\private\priority-master.txt
```

If the launcher cannot start, use this alternative in PowerShell. Run it only when no other server is running.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe jf.py serve
```

**Existing installation.** Stop the old server and any scheduled workers. Back up the entire private installation, including `data`, `private`, `master`, `output`, `jds`, `.env` and `jobfinder.yml`, before changing code. Keep the original computer account for saved credentials. Use the patch on its specified Git base, or try the new ZIP in isolation. Never replace a filled-in configuration with a blank one. Roll back by stopping the pilot and restoring the matching code and database backup together.

## Priority alerts and local drafts

Open a **second PowerShell window** in the same project folder. These commands list available board identifiers and start three example boards. These are examples of supported sources, with no claim that they have an opening today. Use up to five boards you care about. Choose the interval allowed for each source. The example uses the 15-minute software minimum. The default without the interval flag is daily.

```powershell
.\.venv\Scripts\python.exe -m jobfinder.watch --list
.\.venv\Scripts\python.exe -m jobfinder.watch --board greenhouse:hackerrank --board greenhouse:observeai --board ashby:g2 --interval-minutes 15 --prefer-india --include-undated --include-delayed --prepare --loop
```

The command fetches public postings and saves local state. **No Telegram messages are sent by that command.** On first success expect a silent baseline for each board. Existing jobs stay discoverable through a normal scan. Later changes appear in the console. Keep the database and command running. Ctrl+C stops the loop. It installs no scheduled service. Restart with the same flags and working folder. Avoid running a second copy.

- **Turn on personal alerts.** Create a personal Telegram bot with [BotFather](https://t.me/BotFather) and start a private chat with it. Enter `TELEGRAM_BOT_TOKEN` and your own `TELEGRAM_CHAT_ID` in the local `.env` using `notepad .env`. To retrieve the chat ID after messaging your bot, use the optional command below. It reads the token locally and prints only private chat IDs. Verify the destination. Stop the watcher and repeat the long command with `--send` appended. Pending live matches from the past day may also be delivered.
- **What arrives.** Each title alert links to the employer and precedes the deeper eligibility check. India comes first, then worldwide remote, then other regions. This is an ordering preference. Undated roles include first appearances such as Lever. Delayed roles may have been published up to a day earlier. Remove these two inclusion flags for fewer, more strictly dated leads.
- **What gets prepared.** The watcher processes up to five deliveries and five captures per board per pass. The backlog has a one-day window. Each eligible new job with usable text can receive one unapproved [Studio](http://127.0.0.1:8765/resume) draft made from complete supplied bullet lines. It can retain the whole master if it finds no useful signal. Existing drafts stay intact. Missing evidence, identity conflicts and tracked applications require review. No model call is made by this step.
- **Review and apply.** Follow the local console link on your computer. Check the employer URL, location restrictions, experience, missing skills, dates and every bullet. Review the PDF layout, approve the exact version, download it and open the employer form. Submit after checking its answers. Log the actual submission in Application tracker with **Choose exact PDF** for the Studio file. A saved draft or a form visit is not proof of submission.
- **Optional browser help.** In Chrome or Edge, enable developer mode under Extensions and load the local `tools\apply-assist\extension` folder unpacked. Use the local assistant on supported Greenhouse, Lever and Ashby pages. The staged packet is short-lived and limited to supported blank contact fields. Select the file and check any eligibility, sponsorship or consent answers yourself. Other portals remain manual.
- **Failure recovery.** Check board timestamps and the last complete snapshot. A 429 creates a cooldown. An uncertain Telegram response is held to avoid a duplicate. Inspect the private chat before using `--resolve-accepted` or `--resolve-unsent` with the named identifier and its single board. See `docs/priority-watch.md`. A previously scheduled next check remains in force when changing intervals.

Optional private chat ID lookup, after sending a message to your own new bot and filling the local token. This reads recent bot updates and requires network access. If the bot uses a webhook, use its existing administration tools instead.

```powershell
@'
from jobfinder import config
import requests
token = config.env("TELEGRAM_BOT_TOKEN")
if not token:
    raise SystemExit("Set the local bot token first.")
try:
    response = requests.get("https://api.telegram.org/bot" + token + "/getUpdates",
                            timeout=12, allow_redirects=False)
    response.raise_for_status()
    ids = {chat["id"] for item in response.json()["result"]
           if (chat := item.get("message", {}).get("chat", {})).get("type") == "private"}
    print(ids or "Send a private message to your bot first.")
except Exception:
    print("Lookup failed. Check the token and connection privately.")
'@ | .\.venv\Scripts\python.exe -
```

## IBM ICA setup

**Revoke the test credential shared in chat.** The ZIP contains a local `.env` with empty key fields. For a checkout without one, copy `.env.example` once. Only use an account authorized for personal résumé data and job descriptions. If that is unclear, keep the key empty and use the local Studio workflow. A configured model can receive personal data during tailoring and job text during explicitly enabled classification.

IBM Swagger verification on 12 December 2026 returned 27 catalog entries. Both Claude IDs below returned HTTP 200 and OK on separate short prompts. Pricing and personal use permissions remain unverified. Check access again after rotating credentials. Put the replacement key after the equals sign in the local file. Save it as `.env`, with no `.txt` suffix. Restart any running processes. Local file entries override corresponding shell variables. Review any conflicting UI-managed account settings.

```dotenv
JF_PROVIDER=ica
ICA_API_KEY=
ICA_BASE_URL=https://api.servicesessentials.ibm.com/v1/chat-models
ICA_MODEL=claude-sonnet-5-5
ICA_FALLBACK_MODEL=claude-haiku-5-5
ICA_REASONING_EFFORT=
```

The client appends `/chat/completions` once and uses a Bearer header, messages and `stream=false`. The blank reasoning setting omits the optional field. Verify both model IDs. Clear the fallback if it is unavailable. The two diagnostic commands below contact ICA after configuration. The second makes a tiny model call. Review its provider result separately from any missing TeX or master warnings.

```powershell
.\.venv\Scripts\python.exe jf.py ica-models --grep claude
.\.venv\Scripts\python.exe jf.py doctor --ping
```

| Symptom | Next action |
| --- | --- |
| 400 or unknown model | Check the account catalog, URL and exact model ID. Check for an invalid key diagnostic too. |
| 401 or 403 | Check key expiry, network access and entitlement. The client avoids switching models to work around an access denial. |
| 429 | Respect Retry-After. The default ICA tailoring path can move to the configured fallback after two consecutive 429 responses within its retry budget. Probes and one-shot classification do not switch. |
| HTML, malformed JSON or empty content | Check the endpoint, access path and supported parameters. Inspect sanitized errors. Do not paste credentials or private responses into logs. |

**Optional model-generated LaTeX résumé.** This is a separate path from the fast Studio draft. Set `JF_AUTHOR` to your name. Save your private source as `master\resume.tex` and install a working TeX engine such as MiKTeX with `pdflatex`. Use the numeric ID from the first command when prompted. A full job description of at least 200 characters is required.

```powershell
.\.venv\Scripts\python.exe jf.py eligible
$jobId = Read-Host "Enter a reviewed numeric job ID"
.\.venv\Scripts\python.exe jf.py apply $jobId --provider ica
```

Inspect the generated PDF, extracted text, factual claims and changes before using it. The command prepares a file. `--mark-applied` only records an application already submitted. Leave SMTP delivery disabled unless you intentionally configure that separate workflow.

## Vercel setup

**Use this as a private secondary dashboard.** Local data and cloud data are separate. A hosted deployment does not pick up the local watcher or its SQLite files. Avoid entering personal data until access and storage pass the checks below.

1. In [RoleTrail project settings](https://vercel.com/rahul21sais-projects/roletrail/settings), use the repository root, FastAPI, `app.py`, Python 3.13 and `requirements.txt`. Retain `.vercelignore` and `vercel.json`. The static example is a different application. The audited changes require deploying the reviewed source from this package or a branch containing its patch.
2. Restrict project access to the owner. Turn on **Vercel Authentication → All Deployments**. Verify in a signed-out browser that the production domain, custom domains, preview URL and generated URLs all require authentication. Remove public exceptions and share links. If the plan cannot enforce this, stay local until equivalent owner authentication is implemented. The app relies on this external boundary.
3. Create a separate, disposable preview Turso **libSQL** database and private Vercel Blob store. Use the compatible libSQL engine and a region near the function. Give production its own database, tokens and private store. Never give preview or development code production credentials.
4. In Environment Variables, add or verify the settings below for each environment. Use a secure secret generator for new keys. Preserve existing encryption keys. Changing them without migration can make saved credentials unreadable. Keep personal ICA credentials off the host for this pilot.
5. Deploy a protected preview from the reviewed code. Check it first. Promote the reviewed version with production-scoped configuration, then repeat the smoke test. Changes to deployment settings may require a redeploy. No project settings are changed by downloading these files.

| Environment setting | Required value or check |
| --- | --- |
| `JF_HOSTED` and `JF_AUTH_MODE` | `1` and `vercel` |
| `JF_VERCEL_PROTECTION` | `all` only **after** real protection has been verified. This value is an assertion. It cannot protect the site. |
| `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` | Dedicated remote libSQL URL and scoped database token |
| `JF_CREDENTIALS_KEY` | Stable Fernet key, kept separately from the database |
| `BLOB_READ_WRITE_TOKEN` | Token for this environment's own private Blob store |
| `CRON_SECRET` | Random secret of at least 32 characters, used by the scheduled request |
| `JF_ALLOWED_ORIGINS` | Optional comma-separated exact additional HTTPS origins with no trailing slash, path or wildcard |

**Acceptance test.** Signed-out users should see authentication. While signed in, `/api/health` should show libSQL storage. Run two scans of the three pilot boards. Look at each source result and confirm no duplicate listings. Save a job, create a fictional sample résumé, approve it, retrieve the PDF and reopen it after a new deployment. Check document privacy separately. Check `/api/cron/collect` in the logs and the `/api/task/find` receipt after the scheduled window. HTTP success alone can still mean partial coverage.

The checked-in cron runs once daily at 01:30 UTC, nominally 07:00 IST. Actual start time can vary. Manual scans use the same three feeds. The hosted path does not run the continuous priority loop, local extension bridge or LaTeX tailoring. A persistent worker is the next investment if phone access and speed must coexist.
