"""CLI commands for ContainerGuard API administration."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from sqlalchemy import select

from containerguard.core.config import get_settings
from containerguard.core.db import init_db
from containerguard.core.security import hash_password
from containerguard.models.user import User


async def bootstrap_admin(username: str, password: str) -> str:
    """Create or update the single admin account with an argon2id password hash."""
    if len(password) < 12:
        raise ValueError("Admin password must be at least 12 characters long")

    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("CG_DATABASE_URL must be configured")

    manager = init_db(settings.database_url)
    try:
        async with manager.session_factory() as session:
            result = await session.execute(select(User).where(User.username == username))
            existing = result.scalar_one_or_none()
            pw_hash = hash_password(password)
            if existing is None:
                session.add(User(username=username, password_hash=pw_hash))
                action = "created"
            else:
                existing.password_hash = pw_hash
                action = "updated"
            await session.commit()
            return action
    finally:
        await manager.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `cg-api`."""
    parser = argparse.ArgumentParser(prog="cg-api", description="ContainerGuard API CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    boot_parser = subparsers.add_parser(
        "bootstrap-admin",
        help="Create or reset the admin user account",
    )
    boot_parser.add_argument(
        "--username",
        default=os.environ.get("CG_ADMIN_USERNAME", "admin"),
        help="Admin username (default: CG_ADMIN_USERNAME or 'admin')",
    )
    boot_parser.add_argument(
        "--password",
        default=os.environ.get("CG_ADMIN_PASSWORD"),
        help="Admin password (or set CG_ADMIN_PASSWORD, or enter interactively)",
    )

    args = parser.parse_args(argv)
    if args.command == "bootstrap-admin":
        password = args.password
        if not password:
            password = getpass.getpass(f"Password for admin '{args.username}' (min 12 chars): ")
            confirm = getpass.getpass("Confirm password: ")
            if password != confirm:
                print("Error: passwords do not match", file=sys.stderr)
                return 1
        try:
            action = asyncio.run(bootstrap_admin(args.username, password))
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Admin user '{args.username}' {action} successfully.")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
