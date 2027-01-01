"""Commands of fbf-api."""

from __future__ import annotations

import argparse
import logging
import sys

import psycopg
import uvicorn

from fbf.api import __version__
from fbf.api.app import create_app
from fbf.api.database import SchemaError
from fbf.api.settings import Settings, SettingsError
from fbf.api.supervisor import SupervisorRunning, supervise


def main() -> None:
    """Entry point of the ``fbf-api`` command."""
    parser = argparse.ArgumentParser(prog="fbf-api", description="Run FBF studies.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("work", help="run the studies of the queue, until it is stopped")
    commands.add_parser("serve", help="answer HTTP on the local computer")
    arguments = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = Settings.load()
        if arguments.command == "work":
            supervise(settings)
        else:
            uvicorn.run(
                create_app(settings),
                host="127.0.0.1",
                port=settings.port,
                log_level="info",
            )
    except (SettingsError, SchemaError, SupervisorRunning, psycopg.OperationalError) as error:
        sys.exit(f"fbf-api: {error}")
