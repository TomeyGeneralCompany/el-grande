# El Grande installer

Run `bash packaging/build-deb.sh` to build a Debian package. It installs the shop desk, local prospecting and email outreach application, and Qwen controller as systemd user services. The launcher generates a private controller token and starts the outreach service and a 15-minute campaign timer. Sending stays paused until **Settings → Email outreach → Automatic campaign sending** is enabled. Installations need Python 3.10 or later, Tk, ReportLab, Flask, HTTPX, dnspython, and python-dotenv. Text generation needs a local Ollama installation with `qwen3:4b`.

The installer's local build optionally includes `packaging/private/manistee-county-prospects.csv`. This user contact list is excluded from Git. The package seeds it once into the local outreach database; later launches do not overwrite edits. The Prospects screen also scans the public Manistee Area Chamber directory in resumable batches and visits each listed member's public website to find published business emails. Source links and location checks are saved with records. Leads without a recognized Manistee County ZIP or locality are flagged and cannot enter automatic outreach until their location matches the county.

The outreach settings form configures SMTP and IMAP hosts and ports, credentials, sender identity, offer copy, a test recipient, and automatic campaign sending. The Prospect screen displays all 54 initial contacts. Its **Verify emails and draft with local Qwen** action checks the 11 listed addresses with local syntax and DNS verification, qualifies them, and prepares guarded drafts through the local Qwen controller. Preparation sends nothing. Review the drafts and test delivery; once automatic campaign sending is enabled, the timer sends due first emails and later steps within the configured daily cap. Replies pause sequences and opt-outs suppress an address. The outreach dashboard handles suppression, replies, and send history.

The installed desktop workflow does not yet place automatic calls through a standard phone network or the business handset. Its local prospect list preserves the existing business phone numbers for the calling integration.

## Existing installations

The desk opens the existing database at `~/.local/share/el-grande/data/tickets.sqlite3` by default. Use SQLite’s backup command or API to create a consistent backup of a database in WAL mode. Use **Export receipts** under Purchase orders for the receipt cost and reversal history.
