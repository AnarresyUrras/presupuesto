"""Private, offline backup and non-destructive restore of Presupuesto cloud data."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import time
from contextlib import closing, contextmanager


REPO = Path(__file__).resolve().parent
VERSION = 1
SPACE_NAME = re.compile(r"space-[1-9][0-9]{0,18}\.sqlite")
HEX_DIGEST = re.compile(r"[0-9a-f]{64}")


def outside_repo(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError("An absolute path is required")
    if path.is_symlink():
        raise ValueError("Symbolic links are not allowed")
    path = path.resolve()
    if path.is_relative_to(REPO):
        raise ValueError("Data and backups must be outside the repository")
    return path


def database_name(name):
    if (not isinstance(name, str) or not name or Path(name).name != name
            or "/" in name or "\\" in name or ":" in name
            or Path(name).suffix.lower() not in {".db", ".sqlite", ".sqlite3"}):
        raise ValueError("Invalid cloud database filename")
    return name


def regular_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Expected a regular, non-linked file")
    return path


def private_dir(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a private directory")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError("Directory permissions must not allow group or other access")
    return path


@contextmanager
def new_private_dir(path):
    path = outside_repo(path)
    path.mkdir(mode=0o700)  # Exclusive creation; never replace an existing directory.
    try:
        private_dir(path)
        yield path
    except BaseException:
        shutil.rmtree(path)
        raise


def read_only(path):
    return sqlite3.connect(regular_file(path).as_uri() + "?mode=ro", uri=True)


def integrity_check(path):
    with closing(read_only(path)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")


def private_file(path):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    return os.fdopen(fd, "wb")


def fingerprint(path):
    with regular_file(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(source, target):
    with private_file(target):
        pass
    deadline = time.monotonic() + 60

    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("SQLite backup timed out; stop all writers")

    with closing(read_only(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst, pages=128, progress=progress)
        # A standalone backup must not depend on WAL or shared-memory sidecars.
        if dst.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise ValueError("Could not normalize the backup journal mode")
    integrity_check(target)


def cloud_files(cloud_path):
    base = database_name(cloud_path.name)
    auth = regular_file(cloud_path.with_name(base + ".auth.sqlite"))
    files = [(auth, auth.name)]
    if cloud_path.exists() or cloud_path.is_symlink():
        files.append((regular_file(cloud_path), base))
    spaces = cloud_path.with_name(base + ".spaces")
    if spaces.exists() or spaces.is_symlink():
        private_dir(spaces)
        for file in sorted(spaces.iterdir()):
            if SPACE_NAME.fullmatch(file.name):
                files.append((regular_file(file), f"{spaces.name}/{file.name}"))
            elif re.fullmatch(r"space-[1-9][0-9]{0,18}\.sqlite-(wal|shm|journal)", file.name):
                # Native SQLite backup reads committed WAL data; do not copy sidecars.
                regular_file(file)
            else:
                raise ValueError("Unexpected entry in the financial space directory")
    return files


def backup(cloud_db, destination, *, offline_confirmed=False):
    if not offline_confirmed:
        raise ValueError("Stop all application workers and explicitly confirm offline operation")
    cloud_path = outside_repo(cloud_db)
    destination = outside_repo(destination)
    spaces = cloud_path.with_name(cloud_path.name + ".spaces")
    if destination == cloud_path or destination.is_relative_to(spaces):
        raise ValueError("Backup destination must not be a live database path")
    files = cloud_files(cloud_path)
    base = cloud_path.name
    with new_private_dir(destination) as root:
        records = []
        for source, relative in files:
            target = root / relative
            if target.parent != root and not target.parent.exists():
                target.parent.mkdir(mode=0o700)
            snapshot(source, target)
            records.append({"path": relative, "size": target.stat().st_size,
                            "sha256": fingerprint(target)})
        manifest = {"version": VERSION, "cloud_filename": base, "files": records}
        with private_file(root / "manifest.json") as stream:
            stream.write((json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
        verify(root)
    return len(records)


def verify(directory):
    root = private_dir(outside_repo(directory))
    manifest_path = regular_file(root / "manifest.json")
    if manifest_path.stat().st_size > 1024 * 1024:
        raise ValueError("Invalid manifest size")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or type(manifest.get("version")) is not int or manifest["version"] != VERSION:
        raise ValueError("Unsupported backup manifest")
    base = database_name(manifest.get("cloud_filename"))
    records = manifest.get("files")
    if not isinstance(records, list) or not records:
        raise ValueError("Backup file list is missing")

    auth = base + ".auth.sqlite"
    spaces = base + ".spaces"
    seen = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid backup record")
        relative = record.get("path")
        if not isinstance(relative, str) or relative in seen:
            raise ValueError("Invalid or duplicate backup path")
        if relative not in (base, auth):
            prefix, sep, name = relative.partition("/")
            if prefix != spaces or not sep or not SPACE_NAME.fullmatch(name):
                raise ValueError("Unexpected backup path")
            private_dir(root / spaces)
        seen.add(relative)
        file = regular_file(root / relative)
        digest = record.get("sha256")
        size = record.get("size")
        if (type(size) is not int or size <= 0 or not isinstance(digest, str)
                or not HEX_DIGEST.fullmatch(digest) or file.stat().st_size != size
                or fingerprint(file) != digest):
            raise ValueError("Backup file checksum or size mismatch")
        if any(Path(str(file) + suffix).exists() or Path(str(file) + suffix).is_symlink()
               for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError("Backup files must not have SQLite journal sidecars")
        integrity_check(file)
    if auth not in seen:
        raise ValueError("Authentication database is missing")
    expected = {"manifest.json"} | seen
    actual = set()
    for entry in root.iterdir():
        if entry.name == spaces:
            for file in private_dir(entry).iterdir():
                actual.add(f"{spaces}/{file.name}")
        else:
            actual.add(entry.name)
    if expected != actual:
        raise ValueError("Backup contains unlisted or missing files")
    return manifest


def restore(backup_directory, destination, *, offline_confirmed=False):
    if not offline_confirmed:
        raise ValueError("Stop all application workers and explicitly confirm offline operation")
    source = outside_repo(backup_directory)
    destination = outside_repo(destination)
    if destination.is_relative_to(source):
        raise ValueError("Restore directory must not be inside the backup")
    manifest = verify(source)
    with new_private_dir(destination) as root:
        for record in manifest["files"]:
            relative = record["path"]
            target = root / relative
            if target.parent != root and not target.parent.exists():
                target.parent.mkdir(mode=0o700)
            with regular_file(source / relative).open("rb") as src, private_file(target) as dst:
                shutil.copyfileobj(src, dst)
            if target.stat().st_size != record["size"] or fingerprint(target) != record["sha256"]:
                raise ValueError("Restored file checksum or size mismatch")
            integrity_check(target)
    return root / manifest["cloud_filename"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("backup", "restore"):
        command = sub.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
        command.add_argument("--offline-confirmed", action="store_true")
    sub.add_parser("verify").add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            count = backup(args.source, args.destination, offline_confirmed=args.offline_confirmed)
            print(f"Verified backup: {count} SQLite databases")
        elif args.command == "verify":
            manifest = verify(args.directory)
            print(f"Verified backup: {len(manifest['files'])} SQLite databases")
        else:
            cloud_db = restore(args.source, args.destination, offline_confirmed=args.offline_confirmed)
            print(f"Verified restore; new PRESUPUESTO_CLOUD_DB: {cloud_db}")
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Backup/restore stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
