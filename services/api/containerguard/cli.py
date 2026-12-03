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
from containerguard.core.security import generate_host_token, hash_password
from containerguard.models.inventory import Host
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


async def register_host(hostname: str) -> tuple[str, str]:
    """Register or rotate the bearer token for a monitored Docker host."""
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("CG_DATABASE_URL must be configured")

    raw_token, prefix, token_hash = generate_host_token()
    manager = init_db(settings.database_url)
    try:
        async with manager.session_factory() as session:
            result = await session.execute(select(Host).where(Host.hostname == hostname))
            existing = result.scalar_one_or_none()
            if existing is None:
                host = Host(
                    hostname=hostname,
                    status="unknown",
                    token_prefix=prefix,
                    token_hash=token_hash,
                )
                session.add(host)
                action = "created"
            else:
                existing.token_prefix = prefix
                existing.token_hash = token_hash
                action = "rotated"
            await session.commit()
            return action, raw_token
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

    host_parser = subparsers.add_parser(
        "register-host",
        help="Register a host or rotate its cg-hostagent bearer token",
    )
    host_parser.add_argument(
        "--hostname",
        required=True,
        help="Unique hostname for the Docker host",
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

    if args.command == "register-host":
        try:
            action, raw_token = asyncio.run(register_host(args.hostname))
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Host '{args.hostname}' {action}. Store this bearer token securely (shown once):")
        print(raw_token)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
