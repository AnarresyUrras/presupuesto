"""Validate cloud database configuration without opening or creating a database."""
from pathlib import Path
import os

from app import BASE


def cloud_database_path(environ=None):
    """Require an explicit absolute SQLite path outside the source tree."""
    settings = os.environ if environ is None else environ
    value = settings.get("PRESUPUESTO_CLOUD_DB")
    if not value:
        raise ValueError("PRESUPUESTO_CLOUD_DB must be configured")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Cloud database path must be absolute")
    if path.is_symlink():
        raise ValueError("Cloud database must not be a symbolic link")
    path = path.resolve()
    if path.is_relative_to(Path(BASE).resolve()):
        raise ValueError("Cloud database must be outside the source tree")
    if path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
        raise ValueError("Cloud database must have a SQLite filename")
    if not path.parent.is_dir():
        raise ValueError("Cloud database parent directory must exist")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Cloud database path must be a regular file")
    return path


def authentication_database_path(cloud_path):
    """Reject aliases and non-regular authentication database files."""
    path = cloud_path.with_name(cloud_path.name + ".auth.sqlite")
    if path.is_symlink() or path.resolve() == cloud_path.resolve():
        raise ValueError("Invalid authentication database path")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Invalid authentication database file")
    return path
