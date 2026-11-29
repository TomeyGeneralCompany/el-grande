"""Run the paced email campaign only after the owner enables automatic sending."""
import os
import subprocess
import sys
from pathlib import Path

from config import SEQUENCE
from core.logbook import get_logger, setup_logging

setup_logging("automatic-sender")
log = get_logger(__name__)


def main() -> int:
    if os.environ.get("OUTREACH_AUTOSEND_ENABLED", "0") != "1":
        log.info("Automatic email sending is paused in El Grande settings.")
        return 0
    if SEQUENCE["dry_run"]:
        log.error("Automatic email sending is disabled by the code-level send gate.")
        return 2
    root = Path(__file__).resolve().parent
    result = subprocess.run([sys.executable, "-u", "outreach.py", "--live"],
                            cwd=root, check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
