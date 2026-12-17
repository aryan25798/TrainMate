"""One-time migration script to bcrypt-hash remaining plaintext passwords in public.users.

Usage:
    python migrate_plaintext_passwords.py --dry-run
    python migrate_plaintext_passwords.py
"""

from __future__ import annotations

import argparse
import os
import sys

import bcrypt
import psycopg

BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")


def is_bcrypt_hash(value: str | None) -> bool:
    if not value:
        return False
    return value.startswith(BCRYPT_PREFIXES) and len(value) >= 59


def migrate_passwords(dsn: str, dry_run: bool = False, rounds: int = 12) -> int:
    migrated = 0
    with psycopg.connect(dsn) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id, password FROM public.users ORDER BY user_id FOR UPDATE"
                )
                rows = cur.fetchall()
                for user_id, stored_password in rows:
                    if is_bcrypt_hash(stored_password):
                        continue
                    raw = (stored_password or "").strip()
                    if not raw:
                        raise ValueError(f"User {user_id} has empty password; aborting")
                    hashed = bcrypt.hashpw(
                        raw.encode("utf-8"), bcrypt.gensalt(rounds=rounds)
                    ).decode("utf-8")
                    if not dry_run:
                        cur.execute(
                            """
                            UPDATE public.users
                            SET password = %s,
                                updated_date = CURRENT_TIMESTAMP,
                                version = version + 1
                            WHERE user_id = %s
                            """,
                            (hashed, user_id),
                        )
                    migrated += 1
            if dry_run:
                conn.rollback()
    return migrated


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate plaintext passwords to bcrypt")
    parser.add_argument("--dry-run", action="store_true", help="Inspect without writing")
    parser.add_argument("--rounds", type=int, default=12, help="Bcrypt cost factor")
    args = parser.parse_args()

    dsn = os.environ.get("DATABASE_DIRECT_URL") or os.environ.get("DATABASE_URL")
    if not dsn:
        print("ERROR: DATABASE_DIRECT_URL or DATABASE_URL must be set", file=sys.stderr)
        return 1

    count = migrate_passwords(dsn=dsn, dry_run=args.dry_run, rounds=args.rounds)
    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"[{mode}] Plaintext password rows processed: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
