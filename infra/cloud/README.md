# Campus 24/7 on a cloud server: install, first start, backup, restore

Target: one Ubuntu 24.04 LTS VM, 8 vCPU / 32 GB (e2-standard-8). The same code and the same files as the development machine;
only `infra/profiles/cloud.toml` differs (6 API workers, in-flight limit 16 per worker, Postgres 4 GB, **temporary** provider caps). On 4 vCPU / 12 GB take the smaller values named in its first lines.
In use since 30 November 2026; what is installed now is in `docs/PROJECT_STATUS_AND_ROADMAP_20261218.md` and, on the server, in
`/opt/campus247/RELEASE.json`.

## What runs

| Unit | Listens | Role |
|---|---|---|
| `postgresql@17-campus247` | 127.0.0.1:55437 | knowledge database (pgvector, btree_gist) and the shared rate limiter table |
| `campus247-models` | 127.0.0.1:18081, 18082 | embedding (FP32 bge-m3) and reranker; unchanged model and index |
| `campus247-gateway` | 127.0.0.1:8025 | the only process with the provider key, the paid-ledger lease and the daily cap |
| `campus247-api` | 127.0.0.1:8015 | the API, `--workers 6`, shares the port; one worker runs the background jobs (advisory lock) |
| `campus247-worker` | — | the background worker of the knowledge base: reads added documents (scans with Tesseract), crawls the school pages, publishes what was approved and rebuilds the retrieval index |
| `campus247-frontend` | 127.0.0.1:3015 | Next.js frontend (internal) |
| `caddy` | **:443** | HTTPS; the only listener reachable from outside besides SSH (22) |

## What to put on the server (the owner decides which data)

The code needs the same relative layout as the repository, because it confines every path to the workspace:

```
/opt/campus247/                      repository (git checkout or rsync of the release subset)
  uv.lock, pyproject.toml, scripts/, services/, packages/, infra/profiles/, infra/cloud/, apps/web/ (built snapshot)
  data/rag_v2_index/embedded2/       the retrieval index (≈563 MB)
  infra/local/rag-fixture/           model and ONNX artifacts incl. onnx-linux-20261115/ (hash-pinned Linux runtime)
  infra/local/knowledge-platform-20261023/   state: identity files, keys, artifacts (restored from a backup)
  infra/local/public-rag-20261013/   paid ledger (restored from a backup; the gateway continues the counters)
  the receipts named in infrastructure/knowledge/publication.py, and the pages each of them names (≈0.9 MB): they prove that a
                                     file on Google Drive is the one huce.edu.vn links to. Without them the site runs, but withholds
                                     answers about discipline (log: publication_receipt_missing)
```

Real student data and accounts are the owner's decision. Without that decision, move **public knowledge only**: the database dump,
the artifacts and the index, and create fresh synthetic accounts on the server (`scripts/knowledge_platform_student.py`).
Never copy `*-credentials.json`, `bootstrap-password.txt` or `.env` unless the owner explicitly says so.

## Install

```bash
sudo CAMPUS247_ROOT=/opt/campus247 CAMPUS247_DOMAIN=chat.example.edu.vn /opt/campus247/infra/cloud/install.sh
```

Idempotent. It installs packages, the dedicated Postgres cluster on 55437 (role and database created, password written only to
`local-connection.json`, mode 0600), Node.js with a verified checksum, the Python 3.12 environment from `uv.lock`, a 2 GB swap file
(safety net only), the systemd units rendered from the profile, Caddy, the log retention limits, the daily backup timer and a firewall that allows
only 22 and 443. It starts nothing that calls the paid provider.

## First start (in this order)

1. Restore the data: `sudo campus247-restore --backup /path/to/campus247-backup-<stamp> --force` (stop services first).
   The database dump is restored with `pg_restore`; the checksum of every part is verified before anything is written.
   Index builds of the worker are not in a backup: when the restored database names one that is not on this machine, the worker builds it
   again by itself (the API serves `CAMPUS247_RAG_V2_INDEX` until then).
2. Put the provider key in `/opt/campus247/.env` (`DEEPSEEK_API_KEY=...`, mode 0600, owner `campus247`). Only the gateway reads it.
3. Decide the daily cap and edit `[gateway]` in `infra/profiles/cloud.toml` (it ships with 5 USD and 7500 calls a day; beyond either the gateway refuses until midnight),
   then re-run `render_units.py` (install.sh does it) and `systemctl daemon-reload`.
3b. Build the web frontend on the server: `sudo infra/cloud/build_frontend.sh` (pnpm 9.12.0 with the locked dependencies, then a Next.js build;
   about 1 minute, needs the npm registry). It sets `CAMPUS247_FRONTEND_NAME` in `/etc/campus247/campus247.env` to the new snapshot. Verified on Ubuntu 24.04:
   the build succeeds, `/chat /login /knowledge/sources /rooms /tickets` return 200 and the 796 web unit tests pass.
4. `systemctl start campus247-api campus247-worker campus247-frontend caddy`. The units are ordered and become active only when they really answer
   (the models answer `/info` after 20 seconds to 1.5 minutes, the gateway `/health`), so one command is enough; `systemctl restart` of any of
   them is safe (the model unit uses a fresh state directory each time through `start_models.sh`). Caddy proxies to the API on 8015.
   Verified under real systemd in a container (`evals/results/systemd-caddy-20261116/RESULT.md`).
5. Check: `curl -s http://127.0.0.1:8015/health/ready` shows `"status":"ready"`; `curl -s http://127.0.0.1:8025/health` shows `ok`;
   the `knowledge-worker` entry of `/health/ready` says that the background worker is running;
   `journalctl -u campus247-api | grep leader_acquired` shows exactly one leader; open `https://<domain>/chat` and ask one question.
6. Warm up before opening to users: in the 4-CPU simulation the first 100-user burst right after a cold start lost the vector branch on
   about 10 % of retrievals (89 % success), while the same burst on a warm stack reached 99.5 %. After any restart of the models or API,
   ask 5 to 10 different questions (several at once) and wait until `journalctl -u campus247-api | grep rag_v2_vector_stats` reports `failed=0`
   for a full interval before announcing that the service is open.

## Deploy a new version

One command, taken back by itself when a check fails (`infra/cloud/deploy.py`). Only the owner decides that it is run.

```bash
# on the development machine: the committed files only, line endings untouched
python infra/cloud/deploy.py pack --ref v0.2.0 --out campus247-v0.2.0.tar.gz      # prints commit, number of files and SHA-256
# on the server, after copying the bundle there
sudo /opt/campus247/.venv/bin/python /opt/campus247/infra/cloud/deploy.py install /var/tmp/campus247-v0.2.0.tar.gz \
  --public https://<domain> --account /etc/campus247/smoke-account.json
sudo /opt/campus247/.venv/bin/python /opt/campus247/infra/cloud/deploy.py rollback   # take the last one back later
```

- **Order:** healthy before → bundle verified → data backup → copy of everything it replaces → web built beside the running one → API and worker
  stop → files, packages, migration (`migrate --revision latest`), units, Caddyfile, only those that changed → start → eight good readings
  of `/health/ready` in a row, index warm and not stale → `infra/cloud/smoke.py`. Anything else puts the version before it back.
- **Only what passed:** `pack` asks GitHub (`gh`, signed in) and refuses a commit whose checks did not all pass, so wait for the run on `main` after a
  merge. `--unchecked "<reason>"` is for a repair while GitHub is away; the reason stays in `RELEASE.json`.
- **What people notice:** the API is away for about half a minute. Caddy holds new requests until it answers; an answer that is being
  written at that moment is cut off.
- **Database:** a migration only adds (new table, new column that may be empty). Remove or rename in a later version, when the one that
  used it can no longer come back. That is what makes the rollback safe: it never touches the data.
- **Accounts after a rollback:** older code does not know the accounts made or changed in the app: old passwords, roles and closed sessions count
  again. `rollback` first prints who that is (`check_academic_records.py --before-rollback`, identifiers only); lock or reset them before people return.
- **Commands and settings of the kit** (`/usr/local/sbin/campus247-*`, unit drop-ins, journald, logrotate, watchdog) go in with a deploy and come
  out with its rollback. Files somebody added after the deploy stay. A setting changed after it (campus247.env included) goes back too: `rollback`
  names it and keeps the changed file in `<record>/since-<time>/`.
- **Cut off half-way** (power, a killed process): run `rollback`; `install` refuses until then. A lost SSH connection does not stop a deploy; read on in
  `/var/backups/campus247-releases/deploy.log`. "THE ROLLBACK FAILED": the site may be down; repair the named cause and run `rollback` again.
- **Test account:** `{"username": …, "password": …}` of a test student, mode 0600. Without `--account` the smoke test checks pages and refusals only. With it,
  one question is really asked (a fraction of a cent) and one booking is previewed, never confirmed.
- **First time on a server installed before this script:** take `deploy.py` and `smoke.py` out of the bundle into an empty folder and run them there.
- **Not part of a bundle:** state, index, models, and the modules of `infra/local/rag-fixture` that are not in git.
- **Records:** `/var/backups/campus247-releases/HISTORY.jsonl` and one folder per deploy (it holds the environment file: root only).
  `deploy.py status` names the installed commit and every file that was changed on the server by hand, and settings in campus247.env that no code reads (a misspelt name).

## When something is wrong

| What you see | First look | Usual answer |
|---|---|---|
| The page "đang bảo trì", or no answer at all | `systemctl status caddy campus247-api`; `curl -s 127.0.0.1:8015/health/ready` | API starting: wait a minute. Failed: `journalctl -u campus247-api -n 80`; after a deploy: `deploy.py rollback` |
| No answer, SSH neither | console of the cloud provider | start the VM; the services start by themselves (models need about 1.5 minutes) |
| "Trợ lý không nạp được kho tri thức" | `rag_v2` and `knowledge-release` in `/health/ready` | `systemctl restart campus247-models campus247-api`, in that order |
| "Cổng gọi model không trả lời", or answers stop with "đã hết hạn mức" | `curl -s 127.0.0.1:8025/health`; the operations page, daily cap | restart `campus247-gateway`; the cap opens again at midnight |
| "Một dịch vụ chết đi sống lại liên tục" | `journalctl -u <unit> -n 80`, `free -m` | out of memory: see which process, `dmesg -T | grep -i oom` |
| Uploads are refused | `systemctl status clamav-daemon clamav-freshclam` | wait for the signatures (`infra/cloud/wait_scanner.sh`) |
| "Sao lưu cũ hoặc lỗi" | `cat /var/backups/campus247/LAST_BACKUP.json OFFSITE.json OFFSITE_CHECK.json` | disk full, or the off-site password or address is wrong |
| Somebody else uses an account | Quản trị, Tài khoản, Nhật ký đăng nhập | `scripts/rotate_identity.py` (section Safety notes) |

Every alert names its rule. The watchdog runs every minute beside the application: API, gateway, models, web, HTTPS address and certificate,
speech recognition, malware scanner, disk, and services that keep dying. It cannot report that the machine itself is off: for that, set
`domain` and `alert_email` in `infra/gcp/terraform.tfvars` (a check from three regions every minute, with an e-mail).

## Backup and restore

Every Sunday `campus247-offsite-check` reads back the structure and a sample of the off-site copy, and the monthly drill restores the copy
fetched from there, not the one on this disk (when `/etc/campus247/offsite.env` exists). Both show on the operations page and raise an alert.

`campus247-backup` runs daily at about 03:10 (systemd timer) and keeps the 14 newest folders in `/var/backups/campus247`. Each holds the
database dump, every SQLite store through the SQLite backup API (consistent while the API writes), the state files and the part of the
paid ledger that decides the restart snapshot, with a SHA-256 manifest. It also holds the whole learning-materials folder named by
`CAMPUS_LEARNING_CONFIG`, so keep disk space for 14 copies of it. A backup that lacks a learning file is recorded as failed
(`LAST_BACKUP.json`, exit status 3) although it is kept and copied off-site; the monthly drill checks every learning file against
the learning database.

Alerts: the channels of `/etc/campus247/alerts.env` are used by the watchdog, by the API (backup, spend, error rate, quality) and by
the `OnFailure=` alert of the backup, compaction, restore-drill and retrieval-check jobs. **Copy backups off the server** (another host or object storage):
a backup on the same disk does not survive losing the VM. Backups contain secrets (identity files, signing keys, and the password hashes of the accounts kept in the main store): protect them like the server.

Restore rehearsal (do it before going live and after any layout change): `infra/cloud/backup.py verify --backup <dir>`, then restore into
an empty root and start the stack. `restore` refuses to overwrite existing files or a non-empty database unless `--force`.

## Scanned lectures and PowerPoint (campus247-reader)

`campus247-reader.socket` starts `campus247-reader@.service` for every single file: Poppler and Tesseract for a scanned page, LibreOffice
for slides. Each process has a user made for it, no network, no capability, a filter on system calls, 1 GB of memory, a time limit, and
sees none of the server's data; the file and the result travel over the socket. It refuses to work when it is not confined so. Design:
`docs/CLOUD_OCR_WORKER_DESIGN_20261219.md`.

- **Once per server:** `sudo bash infra/cloud/install_reader.sh` (Ubuntu's own packages, about 85 MB to download), then
  `enable_lecture_assistant.py read-files` and a restart of campus247-api. Off again: `enable_lecture_assistant.py stop-reading` and a restart.
- **When a file is not read:** `journalctl -u 'campus247-reader@*'`; `systemd-analyze security campus247-reader@x.service` shows the confinement.

## Documents and crawling (campus247-worker)

Without this unit nothing that is added on the pages Tài liệu and Nguồn tự động ever moves on; both pages then say so, `/health/ready`
shows it, and the watchdog sends `watchdog_knowledge_worker`. The unit reads documents of the knowledge base only, as the user
`campus247`; files of the learning materials go through campus247-reader (below).

- **Memory:** the process that reads one file may use 3 GB of address space; a file that needs more fails by itself. The worker starts the next document only while more than `memory.reserve_mb` of the profile is free, runs at low priority and is the
  first to go when memory runs out. A document that was cut off is taken up again.
- **Disk:** every change of the released documents makes a complete new index build (`data/rag_v2_index/embedded-<id>` and its corpus in
  `data/rag_v2_corpus/`, at least the size of the present index, ≈563 MB). Nothing is deleted unless `CAMPUS247_RAG_V2_KEEP_BUILDS=<n>` is set in
  `/etc/campus247/campus247.env`: then the newest n finished builds (at least 2), the index the API was started with and every build an API
  process still uses are kept. A build that might fill the disk does not start and says so in the journal.
- **Network:** the crawler reads `https://*.huce.edu.vn` only, about one request every 3 seconds, and follows `robots.txt`.
- **Files on Google Drive:** most notices of the student affairs office are one file shown from Google Drive. Google closes the download addresses
  to programs, so the crawler asks the Drive API, which needs a key of the owner (free). Without a key each file is named in the report of the run for a
  person. To set it up: in the Google Cloud console enable "Google Drive API", create an API key, restrict it to that API and to the address of
  this server, then put it in a file and name the file in `/etc/campus247/campus247.env`:

  ```sh
  sudo install -m 0600 -o campus247 -g campus247 /dev/null /etc/campus247/google-drive.key
  sudoedit /etc/campus247/google-drive.key      # the key alone, on one line
  # CAMPUS247_GOOGLE_DRIVE_KEY_FILE=/etc/campus247/google-drive.key
  sudo systemctl restart campus247-worker
  ```

  The key opens only what anybody with the link can open. `google_drive_key_unavailable` in the journal means that the file cannot be read.
- **Check:** `journalctl -u campus247-worker -n 50`; add a small text file on the page Tài liệu and wait until it says "Chatbot đã dùng được".

## Ledgers and logs

The gateway writes two small files per provider call and the model server two or three per inference (about 36,000 files in a heavy day).
`infra/cloud/compact_ledgers.py` archives old records into one tar.gz per day, verified byte for byte before an original is removed
(dry run by default; never run it on the local evidence set). `campus247-compact.timer` runs it daily at 04:20 over every
model-server state directory (`--models-root`); the gateway ledger is left to a manual run, because a restart reads unsettled
reservations by number however old they are. Service logs are in the systemd journal, kept for 30 days
and at most 2 GB (`journald-campus247.conf`).

**Finding one request in the log.** An error answer carries `request_id` (and every answer the header `X-Request-Id`); the same id stands
in brackets on every line written while that request was served, in the API and in the gateway:
`journalctl -u campus247-api -u campus247-gateway --since today | grep <request id>`. A lookup that failed and was worked around is one
line `handled_failure where=… error=… at=file:line repeated=N`, at most once a minute for each place; it never quotes what was asked.

## Malware scanning

Every uploaded or crawled file is scanned before it is registered (`docs/04-architecture/MALWARE_SCANNING_DESIGN_20261117.md`).
`install.sh` installs the Ubuntu `clamav-daemon` and `clamav-freshclam`, replaces `/etc/clamav/clamd.conf` with
`infra/cloud/clamav/clamd.conf` (Unix socket `/run/clamav/clamd.ctl`, no TCP listener; the distribution file is kept as
`clamd.conf.distribution`), downloads the signatures **before** starting the daemon, and adds a drop-in limiting it to 1.5 GB.
The API unit wants and starts after `clamav-daemon`, joins the `clamav` group and sets `CAMPUS247_SCANNER_SOCKET`;
with `CAMPUS247_PROFILE=cloud` it refuses to start without a scanner. Without a verdict (daemon down, signatures older than
72 hours) uploads are refused with 503 and nothing is registered; chat is unaffected.
Check: `infra/cloud/wait_scanner.sh`, `systemctl status clamav-daemon clamav-freshclam`, and the `learning-scanner` entry of `/health/ready`.
Budget about 1 GB of RAM for the daemon (measured 960-973 MB on Windows and Ubuntu).

Acceptance on the VM (the numbers the design document still lists as unmeasured): with the whole stack up run
`sudo infra/cloud/verify_scanner.sh /opt/campus247 10`. It checks the units, the socket mode, that clamd has no TCP listener,
that a clean file passes and EICAR is rejected as the API user, that clamd stays under 1500 MB and at least 1000 MB
(`MIN_AVAILABLE_MB`) remains available for the rest of the stack, then soaks the daemon for the given minutes with a signature
reload every minute (`scripts/scanner_soak.py`, memory trend and errors) and finally checks `upload-scanner` in `/health/ready`.
It prints every measurement; put them into the design document. Longer runs: `scripts/scanner_soak.py --hours 72 --reload-every 120 --socket /run/clamav/clamd.ctl`
(on Windows: omit `--socket`, the daemon is on 127.0.0.1:33100). Tested end to end in an Ubuntu 24.04 systemd container with a stand-in API.

## Lecture assistant on the demo classes

`install_learning.sh` makes the learning store; a lecturer file can be asked about only after two more switches: the school's
(`study_assistant_lecturer_materials` in the learning config) and the lecturer's, on each document. `enable_lecture_assistant.py`
does the first, puts four sample lectures into the demo classes and switches the assistant on through the lecturers' own confirmation:

```
R="runuser -u campus247 -g campus247 -G clamav -- env CAMPUS247_PROFILE=cloud .venv/bin/python -B infra/cloud/enable_lecture_assistant.py"
$R allow && systemctl restart campus247-api      # keeps the config it replaces beside it
$R lectures --pdfs <folder>                      # PDFs from: python evals/lecture_tutor/run_live.py render --publish --out <folder>
$R open-practice && systemctl restart campus247-api && $R practice
$R ask && $R status                              # one paid question a course, then the counts
```

To take it back: `$R forbid` and restart the API; no document can be asked about then, whatever its own switch says.
The operations page counts the assistant's answers and failures, and the rule `lecture_assistant_failing` reports it.

## Safety notes

- API, gateway, models and Postgres bind to loopback only; the firewall allows 22 and 443.
- The API holds no provider key; the gateway holds it and enforces the cap; the cap is checked before every call.
- `ENVIRONMENT=development` in the env file keeps the demo guards the code expects; changing it is the owner's decision. The API makes
  its own random keys (`confirmation-signing.key`, `identity-secret.key` in the state folder) and refuses to start with a public default.
- Leaked password, lost laptop, copied backup: `python scripts/rotate_identity.py password --identity <account file> --username <name>`
  gives a new password and signs everyone of that file out; `signing-key --identity <account file>` only signs them out. No restart.
- Who signed in, and who was refused: Quản trị, Tài khoản, Nhật ký đăng nhập (90 days). The server alert channel reports 30 refused
  sign-ins in 10 minutes and an administrator who signs in from a network never used before.
- Updating: section "Deploy a new version". The supervisor restarts a dead worker; another worker takes over the background jobs.
