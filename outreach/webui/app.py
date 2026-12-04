"""Copyright (c) 2026 Tomey General Company, LLC. All rights reserved."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from flask import Flask, Response, jsonify, request, send_file

BASE = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
# app.py is executed by path, which puts webui/ at sys.path[0]. Keep the
# outreach project root ahead of it so `from dialer import bridge` resolves to
# outreach/dialer/, not webui/dialer.py (this route module).
if str(BASE) in sys.path:
    sys.path.remove(str(BASE))
sys.path.insert(0, str(BASE))

from config import IDENTITY_IS_PLACEHOLDER, SEQUENCE, TEST_SEND_ADDRESS  # noqa: E402
from sequencer import mailer                                            # noqa: E402
from storage import campaigns, store                                    # noqa: E402
from webui.dialer import bp as dialer_bp                                # noqa: E402
from webui.outreach_api import bp as outreach_api_bp                    # noqa: E402
from webui.prospects import bp as prospects_bp                          # noqa: E402
from webui.theme import EL_GRANDE_CSS                                   # noqa: E402

app = Flask(__name__)
app.register_blueprint(outreach_api_bp)
app.register_blueprint(prospects_bp)
app.register_blueprint(dialer_bp)

_run = {
    "proc": None,
    "events": [],
    "done": True,
    "kind": None,
    "label": None,
    "lock": threading.Lock(),
}

_MARKERS = (
    ("@@LEAD@@", "lead"),
    ("@@LEADUPDATE@@", "leadupdate"),
    ("@@CURSOR@@", "cursor"),
    ("@@SYNC@@", "sync"),
)


def _pump_stdout(proc):
    for raw in iter(proc.stdout.readline, ""):
        line = raw.rstrip("\n")
        evt = ("log", line)
        for prefix, etype in _MARKERS:
            if line.startswith(prefix):
                evt = (etype, line[len(prefix):])
                break
        with _run["lock"]:
            _run["events"].append(evt)
    proc.stdout.close()
    proc.wait()
    with _run["lock"]:
        _run["done"] = True
        _run["events"].append(("done", ""))


def _launch(cmd: list[str], label: str, kind: str = "job"):
    with _run["lock"]:
        if _run["proc"] and _run["proc"].poll() is None:
            return jsonify({"error": "A background job is already running."}), 409
        _run["events"] = []
        _run["done"] = False
        _run["kind"] = kind
        _run["label"] = label
    env = {
        **os.environ,
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "LEADSCAN_EMIT_JSON": "1",
    }
    proc = subprocess.Popen(
        cmd, cwd=str(BASE), env=env, text=True, encoding="utf-8", bufsize=1,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    _run["proc"] = proc
    threading.Thread(target=_pump_stdout, args=(proc,), daemon=True).start()
    return jsonify({"ok": True, "command": label})


@app.route("/el-grande-theme.css")
def theme_css():
    return Response(EL_GRANDE_CSS, mimetype="text/css")


@app.route("/brand/logo.png")
def brand_logo():
    try:
        import office_settings
        custom = office_settings.custom_logo_path()
        if custom and Path(custom).is_file():
            return send_file(custom)
    except Exception:
        pass
    for candidate in (
        BASE.parent / "integrations" / "all_by_devoll" / "brand" / "tomey.png",
        Path("/opt/el-grande/integrations/all_by_devoll/brand/tomey.png"),
    ):
        if candidate.is_file():
            return send_file(candidate, mimetype="image/png")
    return Response(status=404)


@app.route("/")
def index():
    return send_file(HERE / "index.html")


@app.route("/outreach")
@app.route("/outreach/campaigns")
@app.route("/outreach/sender")
@app.route("/outreach/sequences")
def outreach_page():
    return send_file(HERE / "outreach.html")


@app.route("/terminal")
def terminal_page():
    return send_file(HERE / "terminal.html")


@app.route("/start", methods=["POST"])
def start_search():
    data = request.get_json(force=True, silent=True) or {}
    niche = str(data.get("niche") or "").strip()
    city = str(data.get("city") or "").strip()
    url = str(data.get("url") or "").strip()
    if not url and (not niche or not city):
        return jsonify({"error": "Enter a business type and location, or paste a Maps URL."}), 400
    cmd = [sys.executable, "-u", "main.py"]
    if url:
        cmd += ["--url", url]
    else:
        cmd.append(f"{niche} in {city}")
    if data.get("limit"):
        cmd += ["--limit", str(max(1, min(100, int(data["limit"]))))]
    if data.get("minRating"):
        cmd += ["--min-rating", str(float(data["minRating"]))]
    if data.get("withWebsite"):
        cmd.append("--with-website")
    if data.get("skipClosed"):
        cmd.append("--skip-closed")
    return _launch(cmd, " ".join(cmd[2:]), kind="scrape")


@app.route("/api/qualify/start", methods=["POST"])
def qualify_start():
    data = request.get_json(force=True, silent=True) or {}
    cmd = [sys.executable, "-u", "qualify.py"]
    if data.get("force"):
        cmd.append("--force")
    return _launch(cmd, "qualify.py", kind="qualify")


@app.route("/api/prospects/prepare", methods=["POST"])
def prepare_initial_prospects():
    return _launch(
        [sys.executable, "-u", "prepare_initial_contacts.py"],
        "prepare saved prospects",
        kind="prepare_initial_contacts",
    )


@app.route("/api/prospects/discover", methods=["POST"])
def discover_manistee_prospects():
    return _launch(
        [sys.executable, "-u", "discover_manistee_businesses.py"],
        "discover Chamber businesses",
        kind="discover_manistee_businesses",
    )


@app.route("/api/outreach/start", methods=["POST"])
def outreach_start():
    return _launch(
        [sys.executable, "-u", "outreach.py"],
        "outreach.py (dry run)",
        kind="outreach",
    )


@app.route("/api/outreach/stats")
def outreach_stats():
    with store.connect() as conn:
        return jsonify(store.outreach_stats(conn))


@app.route("/api/outreach/sequences")
def outreach_sequences():
    with store.connect() as conn:
        return jsonify(store.all_sequences(conn))


@app.route("/api/outreach/send-campaign", methods=["POST"])
def outreach_send_campaign():
    data = request.get_json(force=True, silent=True) or {}
    query = str(data.get("query") or "").strip()
    count = data.get("count")
    order = str(data.get("order") or "oldest")
    if not query:
        return jsonify({"error": "Select a campaign first."}), 400
    if not isinstance(count, int) or count < 1:
        return jsonify({"error": "Enter a positive email count."}), 400
    if order not in ("oldest", "latest", "score"):
        return jsonify({"error": "Invalid send order."}), 400
    if SEQUENCE.get("dry_run", True):
        return jsonify({"error": "Live sending is disabled in configuration."}), 400
    if IDENTITY_IS_PLACEHOLDER:
        return jsonify({"error": "Finish setting up your business identity in Settings first."}), 400
    now = datetime.now().isoformat(timespec="seconds")
    with store.connect() as conn:
        rows = campaigns.campaigns(conn, now)
    avail = next((r["due_now"] for r in rows if r["query"] == query), 0)
    if count > avail:
        return jsonify({"error": f"Only {avail} email(s) due right now for '{query}'."}), 400
    cmd = [
        sys.executable, "-u", "outreach.py",
        "--campaign", query, "--count", str(count),
        "--order", order, "--live", "--skip-replies",
    ]
    return _launch(cmd, f"send {count} to '{query}'", kind="outreach_campaign")


@app.route("/api/outreach/test-send", methods=["POST"])
def outreach_test_send():
    if not TEST_SEND_ADDRESS:
        return jsonify({"ok": False, "error": "Set TEST_SEND_ADDRESS or SMTP_EMAIL in Settings first."}), 400
    result = mailer.send_email(
        TEST_SEND_ADDRESS,
        "El Grande — test email",
        "This is a safe test email sent only to your configured test address.\n\nNo prospects were emailed.",
        dry_run=False,
    )
    if result.status == "sent":
        return jsonify({"ok": True, "message": f"Sent test email to {TEST_SEND_ADDRESS}"})
    return jsonify({"ok": False, "error": result.error or "Test send failed"}), 500


@app.route("/api/status")
def run_status():
    with _run["lock"]:
        running = not _run["done"]
        return jsonify({
            "running": running,
            "kind": _run["kind"] if running else None,
            "command": _run["label"] if running else None,
        })


@app.route("/stream")
def stream():
    def _events():
        idx = 0
        while True:
            with _run["lock"]:
                chunk = _run["events"][idx:]
                idx = len(_run["events"])
                finished = _run["done"] and not chunk
            for etype, payload in chunk:
                yield f"event: {etype}\ndata: {payload}\n\n"
                if etype == "done":
                    return
            if finished:
                yield "event: done\ndata: \n\n"
                return
            time.sleep(0.25)

    return Response(
        _events(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5050"))
    app.run(host="127.0.0.1", port=port, threaded=True)
