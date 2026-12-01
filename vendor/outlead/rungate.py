"""Run the qualification gate over stored leads.

    python rungate.py --vertical "Emergency Plumbing"
    python rungate.py --vertical "Emergency Plumbing" --query "plumber in Manchester"
    python rungate.py --list

Reads the database and writes back to it. Nothing here can send an email — the
gate decides who is worth contacting, never contacts anyone.
"""

import argparse

from core import llm
from core.logbook import setup_logging
from qualifier import gate, profiles
from storage import gate_store, store


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate stored leads.")
    parser.add_argument("--vertical", help="vertical name or slug")
    parser.add_argument("--query", help="gate one scrape query instead of a "
                                        "whole vertical")
    parser.add_argument("--list", action="store_true", help="list verticals")
    parser.add_argument("--no-sheets", action="store_true",
                        help="accepted for compatibility; Sheets export is disabled")
    parser.add_argument("--rejudge", action="store_true",
                        help="ask the LLM again instead of reusing stored "
                             "verdicts — needed after editing a vertical's "
                             "profile, since the cached answer was formed "
                             "against the old prompt")
    args = parser.parse_args()

    setup_logging("gate")
    if args.list:
        for name in profiles.names():
            print(" ", name)
        return 0
    if not args.vertical:
        parser.error("--vertical is required (see --list)")

    conn = store.connect()
    leads = gate_store.leads_for_query(conn, args.query) if args.query else None
    before = llm.spent_usd()
    summary = gate.run(conn, args.vertical, leads, rejudge=args.rejudge)
    conn.close()
    if not summary:
        return 1

    spent = llm.spent_usd() - before
    print(f"\n  {summary['in']} in -> {summary['leads']} leads "
          f"({summary['door1']} with evidence, {summary['door2']} structural), "
          f"{summary['dropped']} dropped")
    print(f"  judge cost this run: ${spent:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
