"""Developer CLI for the 6 tools: python3 -m hub_lib.cli <command>.

Exit codes match the skill's script contract: 2 bad args (argparse), 3 auth.
"""
import argparse
import json
import sys

from . import tools
from .errors import AuthError
from .storage import FileStorage


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hub_lib", description="Brightspace Hub tools CLI")
    parser.add_argument("--data-dir", default=None, help="state dir (default: ~/.brightspace-student-hub)")
    parser.add_argument("--max-age", type=int, default=60, help="cache TTL in minutes; 0 forces live fetch")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("announcements")
    p_deadlines = sub.add_parser("deadlines")
    p_deadlines.add_argument("--days", type=int, default=14)
    sub.add_parser("grades")
    sub.add_parser("piazza-unread")
    sub.add_parser("summary")
    p_refresh = sub.add_parser("refresh")
    p_refresh.add_argument("scope", nargs="?", default="all",
                           choices=["all", "learn", "piazza", "crowdmark"])

    args = parser.parse_args(argv)
    storage = FileStorage(base_dir=args.data_dir)

    try:
        if args.command == "announcements":
            result = tools.get_announcements(storage, max_age_minutes=args.max_age)
        elif args.command == "deadlines":
            result = tools.get_deadlines(storage, days=args.days, max_age_minutes=args.max_age)
        elif args.command == "grades":
            result = tools.get_grades(storage, max_age_minutes=args.max_age)
        elif args.command == "piazza-unread":
            result = tools.get_piazza_unread(storage, max_age_minutes=args.max_age)
        elif args.command == "summary":
            result = tools.get_weekly_summary(storage, max_age_minutes=args.max_age)
        else:  # refresh
            result = tools.refresh_now(storage, scope=args.scope)
    except AuthError as e:
        print(f"AUTH ERROR: {e}\nRefresh the session cookies and retry.", file=sys.stderr)
        return 3

    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
