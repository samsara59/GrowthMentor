"""Shared SQLite connection defaults for GrowthMentor application stores."""
import sqlite3
import time
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

def connect_sqlite(path, *, timeout=20, create_parent=False, foreign_keys=True):
    """Open a writable SQLite connection with consistent row handling.

    ``foreign_keys`` is explicit because some legacy ledgers intentionally use
    no FK enforcement; the default preserves the original helper contract.
    """
    path = Path(path)
    if create_parent:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=timeout)
    db.row_factory = sqlite3.Row
    if foreign_keys:
        db.execute("PRAGMA foreign_keys=ON")
    return db


def connect_sqlite_readonly(path, *, timeout=20, query_only=False, row_factory=sqlite3.Row):
    """Open an existing SQLite database using URI read-only mode.

    ``query_only`` enables the stronger SQLite PRAGMA used by inspection paths.
    URI ``mode=ro`` always prevents writes to the source database. Missing files
    are not created and retain sqlite3's normal error behavior.
    """
    path = Path(path)
    uri = path.resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=timeout)
    db.row_factory = row_factory
    try:
        if query_only:
            db.execute("PRAGMA query_only=ON")
    except Exception:
        db.close()
        raise
    return db


@contextmanager
def readonly_sqlite(
    path, *, timeout=20, query_only=False, missing_ok=False, row_factory=sqlite3.Row
) -> Iterator[sqlite3.Connection | None]:
    """Yield a read-only connection and close it on exit.

    With ``missing_ok=True``, missing or non-file paths yield ``None``.
    """
    path = Path(path)
    if missing_ok and not path.is_file():
        yield None
        return
    db = connect_sqlite_readonly(path, timeout=timeout, query_only=query_only, row_factory=row_factory)
    try:
        yield db
    finally:
        db.close()


def optional_source_db(path: str | Path):
    """Open an optional RSI source using its existing ten-second read timeout."""
    return readonly_sqlite(path, timeout=10, missing_ok=True)


def backup_sqlite(source: Path, destination: Path, *, timeout: float = 5) -> None:
    """Copy committed data, including WAL pages, to a fresh staging file."""
    if destination.exists():
        raise FileExistsError(destination)
    with readonly_sqlite(source, timeout=timeout) as db, closing(sqlite3.connect(destination)) as copy:
        last_progress = time.monotonic()
        def observe(status, remaining, total):
            nonlocal last_progress
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                if time.monotonic()-last_progress >= timeout:
                    raise TimeoutError("数据库持续被占用，请稍后重试。")
            else:
                last_progress=time.monotonic()
        db.backup(copy,pages=256,progress=observe,sleep=0.05)


@contextmanager
def temporary_snapshot(source, *, prefix="gm_read_", filename="snapshot.db") -> Iterator[Path]:
    """Close both connections before yielding a disposable, writable database."""
    if not filename or Path(filename).name != filename or filename == "..":
        raise ValueError("snapshot filename must be a single file name")
    with tempfile.TemporaryDirectory(prefix=prefix) as folder:
        path = Path(folder) / filename
        backup_sqlite(source, path)
        yield path


def open_query_only(path: str | Path) -> sqlite3.Connection:
    return connect_sqlite_readonly(path, timeout=5, query_only=True)


class SQLiteFile:
    """Constructing a path must never touch the filesystem."""

    def __init__(self, path: str | Path):
        self.path = Path(path)


class LegacyLedger:
    """Memory, governance and run history use the original ten-second policy."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path, timeout=10, foreign_keys=False)


class RSILedger(SQLiteFile):
    """P5 and P6 create directories only during explicit initialization."""

    def __init__(self, path: str | Path, *, create: bool = False):
        super().__init__(path)
        self.root = self.path.parent.parent
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.ensure_schema()

    def connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.path)

    def ensure_schema(self) -> None:
        raise NotImplementedError


class SQLiteStore(SQLiteFile):
    def connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.path, create_parent=True)

    def connect_readonly(self) -> sqlite3.Connection:
        return open_query_only(self.path)


class LazySQLiteStore(SQLiteStore):
    """Stores whose schema must be initialized only on explicit request."""

    def __init__(self, path: str | Path, *, create: bool = False):
        super().__init__(path)
        if create:
            self.ensure_schema()

    def ensure_schema(self) -> None:
        raise NotImplementedError


class BridgeStore:
    """Evidence and cross-project ledgers share a separate ten-second connection."""

    def __init__(self, db_path: str | Path, *, create: bool = False):
        self.db_path = Path(db_path)
        if create:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path, timeout=10)

    def _ensure_schema(self) -> None:
        raise NotImplementedError
