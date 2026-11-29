# El Grande installer

Run `bash packaging/build-deb.sh` to build a Debian package. It installs the Python job desk and the local Qwen controller as two systemd user services. The launcher generates a 384-bit shared token in the user's mode-600 environment file. It requires Python 3.10 or later, Tk for launcher messages, ReportLab for PDF invoices, and a local Ollama installation with `qwen3:4b` available for inference. Run `bash packaging/smoke-standalone.sh` to exercise the extracted package.

## Existing installations

The desk opens the existing database at `~/.local/share/el-grande/data/tickets.sqlite3` by default. Use SQLite’s backup command or API to create a consistent backup of a database in WAL mode. Use **Export receipts** under Purchase orders for the receipt cost and reversal history.
