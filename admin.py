"""
ADMIN TOOL — admin.py
======================
Command-line tool for managing the file server:
  - Add / remove users
  - List all users
  - Reset passwords
  - View active sessions (via server STATUS command)
  - Show server log tail

Usage examples:
  python admin.py add-user alice password123
  python admin.py remove-user alice
  python admin.py list-users
  python admin.py reset-password alice newpass456
  python admin.py log --lines 50
"""

import sys
import json
import hashlib
import argparse
from pathlib import Path
from datetime import datetime

BASE_DIR   = Path(__file__).parent.resolve()
USERS_FILE = BASE_DIR / "users.json"
LOG_FILE   = BASE_DIR / "server.log"


def load_users() -> dict:
    if not USERS_FILE.exists():
        return {}
    with open(USERS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_users(data: dict):
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


# ─────────────────────────────────────────────
#  COMMANDS
# ─────────────────────────────────────────────
def cmd_add_user(args):
    data = load_users()
    if args.username in data:
        print(f"[ERROR] User '{args.username}' already exists.")
        sys.exit(1)
    data[args.username] = {
        "pw_hash": hash_password(args.password),
        "created": str(datetime.now()),
    }
    save_users(data)
    user_dir = BASE_DIR / "shared_files" / args.username
    user_dir.mkdir(parents=True, exist_ok=True)
    print(f"[OK] User '{args.username}' created. Home: {user_dir}")


def cmd_remove_user(args):
    data = load_users()
    if args.username not in data:
        print(f"[ERROR] User '{args.username}' not found.")
        sys.exit(1)
    del data[args.username]
    save_users(data)
    print(f"[OK] User '{args.username}' removed from credentials.")
    print(f"     Files in shared_files/{args.username}/ were NOT deleted.")
    print(f"     Delete manually if needed.")


def cmd_list_users(args):
    data = load_users()
    if not data:
        print("No users found.")
        return
    print(f"{'USERNAME':<20}  {'CREATED'}")
    print("─" * 50)
    for uname, info in data.items():
        created = info.get("created", "unknown")[:19]
        print(f"{uname:<20}  {created}")


def cmd_reset_password(args):
    data = load_users()
    if args.username not in data:
        print(f"[ERROR] User '{args.username}' not found.")
        sys.exit(1)
    data[args.username]["pw_hash"] = hash_password(args.new_password)
    data[args.username]["pw_changed"] = str(datetime.now())
    save_users(data)
    print(f"[OK] Password reset for '{args.username}'.")


def cmd_log(args):
    if not LOG_FILE.exists():
        print("No log file found.")
        return
    lines = LOG_FILE.read_text(encoding="utf-8").splitlines()
    n = args.lines if args.lines else 40
    print(f"─── Last {n} log entries ───")
    for line in lines[-n:]:
        print(line)


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="File Server Admin Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python admin.py add-user alice password123
  python admin.py remove-user alice
  python admin.py list-users
  python admin.py reset-password alice newpass456
  python admin.py log --lines 100
""")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add-user", help="Add a new user")
    p_add.add_argument("username")
    p_add.add_argument("password")
    p_add.set_defaults(func=cmd_add_user)

    p_rem = sub.add_parser("remove-user", help="Remove a user")
    p_rem.add_argument("username")
    p_rem.set_defaults(func=cmd_remove_user)

    p_lst = sub.add_parser("list-users", help="List all users")
    p_lst.set_defaults(func=cmd_list_users)

    p_rst = sub.add_parser("reset-password", help="Reset a user's password")
    p_rst.add_argument("username")
    p_rst.add_argument("new_password")
    p_rst.set_defaults(func=cmd_reset_password)

    p_log = sub.add_parser("log", help="Show server log tail")
    p_log.add_argument("--lines", type=int, default=40, help="Number of lines (default 40)")
    p_log.set_defaults(func=cmd_log)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
