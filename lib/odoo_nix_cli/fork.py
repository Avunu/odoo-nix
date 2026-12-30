"""`odoo db fork`: a second copy of a database in about the time it takes to ask.

PostgreSQL 18 can make a database's files with the filesystem's copy-on-write
clone (file_copy_method), on btrfs, XFS and APFS among others: nothing is copied
until one side changes it. An older server, or another filesystem, makes a full
copy, which is the same database, later.

The filestore is hard-linked. Odoo names a file by its contents and never writes
to one that exists, so two databases can share it; removing it from one leaves
the other's.
"""

from __future__ import annotations

import os
import re
import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path

#: PostgreSQL's NAMEDATALEN - 1; it truncates a longer name without failing.
MAX_NAME = 63


def database_name(text: str) -> str:
    """A branch's name as a database's, by the Database Manager's own rule."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-._")[:MAX_NAME].rstrip("-._")


def _create(cr, source: str, dest: str, strategy: str) -> None:
    from psycopg2 import errors, sql

    statement = sql.SQL("CREATE DATABASE {} TEMPLATE {}{}").format(
        sql.Identifier(dest), sql.Identifier(source), sql.SQL(strategy)
    )
    # A template must have no other session, and a running server opens a new one
    # as soon as it loses the last.
    for attempt in range(20):
        cr.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (source,),
        )
        try:
            cr.execute(statement)
            return
        except errors.ObjectInUse:
            if attempt == 19:
                raise
            time.sleep(0.1)


def fork_database(connect: Callable, source: str, dest: str) -> bool:
    """Copy `source` to the new database `dest`. True when the server was able to
    clone the files. `connect(name)` opens an autocommit psycopg2 connection."""
    from psycopg2 import Error, errors

    admin = connect("postgres")
    try:
        version = admin.server_version
        clone = version >= 180000
        with admin.cursor() as cr:
            if clone:
                try:
                    cr.execute("SET file_copy_method = 'clone'")
                except errors.InvalidParameterValue:  # not on this platform
                    clone = False
            if clone:
                # The first read of a freshly loaded row marks it on its page,
                # and the page is then no longer shared. Mark them all once,
                # here; the next fork finds nothing left to do.
                conn = connect(source)
                try:
                    with conn.cursor() as source_cr:
                        source_cr.execute("VACUUM (FREEZE)")
                finally:
                    conn.close()
            strategy = " STRATEGY FILE_COPY" if version >= 150000 else ""
            try:
                _create(cr, source, dest, strategy)
            except (errors.DuplicateDatabase, errors.ObjectInUse):
                raise
            except Error:
                if not clone:
                    raise
                # A filesystem that cannot clone.
                clone = False
                cr.execute("SET file_copy_method = 'copy'")
                _create(cr, source, dest, strategy)
    finally:
        admin.close()
    # What Odoo's own duplicate renews: two databases with one uuid are one
    # database to Odoo's services, and with one secret share sessions.
    conn = connect(dest)
    try:
        with conn.cursor() as cr:
            for key in ("database.uuid", "database.secret"):
                cr.execute(
                    "UPDATE ir_config_parameter SET value = %s WHERE key = %s",
                    (str(uuid.uuid4()), key),
                )
    finally:
        conn.close()
    return clone


def _link(source: str, dest: str) -> None:
    try:
        os.link(source, dest)
    except OSError:  # another filesystem, or one without hard links
        shutil.copy2(source, dest)


def fork_filestore(source: Path, dest: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, dest, copy_function=_link)
