import sqlite3
import secrets
import json
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DATABASE_PATH = Path(__file__).resolve().with_name("quick_notes.db")


def get_connection(database_path: str | Path = DATABASE_PATH) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database_path: str | Path = DATABASE_PATH) -> None:
    with closing(get_connection(database_path)) as connection, connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_sessions (
                session_id TEXT PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                data_json TEXT NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS auth_sessions_expires_at_idx "
            "ON auth_sessions (expires_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_security_settings (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                password_hash TEXT NOT NULL,
                password_version TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                browser_id TEXT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Personal',
                priority TEXT NOT NULL DEFAULT 'Medium',
                is_favorite INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(notes)").fetchall()
        }
        if "user_id" not in columns:
            connection.execute(
                "ALTER TABLE notes ADD COLUMN user_id INTEGER REFERENCES users(id) "
                "ON DELETE CASCADE"
            )
        if "browser_id" not in columns:
            connection.execute("ALTER TABLE notes ADD COLUMN browser_id TEXT")
        for column, definition in (
            ("is_pinned", "INTEGER NOT NULL DEFAULT 0"),
            ("is_archived", "INTEGER NOT NULL DEFAULT 0"),
            ("is_deleted", "INTEGER NOT NULL DEFAULT 0"),
            ("is_private", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in columns:
                connection.execute(f"ALTER TABLE notes ADD COLUMN {column} {definition}")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS app_migrations (
                name TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS security_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                password_hash TEXT NOT NULL,
                password_version TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        security_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(security_settings)"
            ).fetchall()
        }
        if "password_version" not in security_columns:
            connection.execute(
                "ALTER TABLE security_settings "
                "ADD COLUMN password_version TEXT NOT NULL DEFAULT ''"
            )
        settings = connection.execute(
            "SELECT id, password_version FROM security_settings"
        ).fetchall()
        for setting in settings:
            if not setting["password_version"]:
                connection.execute(
                    "UPDATE security_settings SET password_version = ? WHERE id = ?",
                    (secrets.token_urlsafe(32), setting["id"]),
                )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS private_sessions (
                session_id TEXT PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                browser_id TEXT,
                password_version TEXT NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        private_session_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(private_sessions)"
            ).fetchall()
        }
        if "user_id" not in private_session_columns:
            connection.execute(
                "ALTER TABLE private_sessions ADD COLUMN user_id INTEGER "
                "REFERENCES users(id) ON DELETE CASCADE"
            )
        if "browser_id" not in private_session_columns:
            connection.execute(
                "ALTER TABLE private_sessions ADD COLUMN browser_id TEXT"
            )
        pinned_migration = connection.execute(
            "SELECT 1 FROM app_migrations WHERE name = ?",
            ("pin_existing_active_notes",),
        ).fetchone()
        if pinned_migration is None:
            connection.execute(
                """
                UPDATE notes
                SET is_pinned = 1
                WHERE is_pinned = 0 AND is_archived = 0 AND is_deleted = 0
                """
            )
            connection.execute(
                "INSERT INTO app_migrations (name, applied_at) VALUES (?, ?)",
                (
                    "pin_existing_active_notes",
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS notes_created_at_idx ON notes (created_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                browser_id TEXT,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                reminder_description TEXT NOT NULL,
                reminder_date TEXT NOT NULL,
                reminder_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Completed')),
                notified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        reminder_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(reminders)"
            ).fetchall()
        }
        if "user_id" not in reminder_columns:
            connection.execute(
                "ALTER TABLE reminders ADD COLUMN user_id INTEGER "
                "REFERENCES users(id) ON DELETE CASCADE"
            )
        if "browser_id" not in reminder_columns:
            connection.execute("ALTER TABLE reminders ADD COLUMN browser_id TEXT")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS note_imports (
                browser_id TEXT NOT NULL,
                source_note_id INTEGER NOT NULL,
                note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                imported_at TEXT NOT NULL,
                PRIMARY KEY (browser_id, source_note_id)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS notes_user_id_idx ON notes (user_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS reminders_user_id_idx "
            "ON reminders (user_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS reminders_due_idx "
            "ON reminders (status, notified, reminder_date, reminder_time)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS notes_browser_id_idx "
            "ON notes (browser_id, created_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS reminders_browser_id_idx "
            "ON reminders (browser_id, reminder_date, reminder_time)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS private_sessions_browser_id_idx "
            "ON private_sessions (browser_id, expires_at)"
        )


def create_user(
    name: str,
    email: str,
    password_hash: str,
    database_path: str | Path = DATABASE_PATH,
) -> dict[str, Any]:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO users (name, email, password_hash, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                name,
                email,
                password_hash,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        user_id = cursor.lastrowid
    user = get_user_by_id(user_id, database_path)
    if user is None:
        raise sqlite3.DatabaseError("The user was created but could not be retrieved.")
    return user


def get_user_by_email(
    email: str,
    database_path: str | Path = DATABASE_PATH,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection:
        row = connection.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    return dict(row) if row is not None else None


def get_user_by_id(
    user_id: int,
    database_path: str | Path = DATABASE_PATH,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection:
        row = connection.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def save_server_session(
    session_id: str,
    user_id: int | None,
    data: dict[str, Any],
    expires_at: float,
    database_path: str | Path = DATABASE_PATH,
) -> None:
    with closing(get_connection(database_path)) as connection, connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE expires_at <= ?",
            (time.time(),),
        )
        connection.execute(
            """
            INSERT INTO auth_sessions (session_id, user_id, data_json, expires_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                user_id = excluded.user_id,
                data_json = excluded.data_json,
                expires_at = excluded.expires_at
            """,
            (session_id, user_id, json.dumps(data), expires_at),
        )


def load_server_session(
    session_id: str,
    database_path: str | Path = DATABASE_PATH,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection:
        row = connection.execute(
            """
            SELECT session_id, user_id, data_json, expires_at
            FROM auth_sessions WHERE session_id = ?
            """,
            (session_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_server_session(
    session_id: str,
    database_path: str | Path = DATABASE_PATH,
) -> None:
    with closing(get_connection(database_path)) as connection, connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE session_id = ?",
            (session_id,),
        )


def get_security_password_hash(
    database_path: str | Path = DATABASE_PATH,
    *,
    user_id: int | None = None,
) -> str | None:
    with closing(get_connection(database_path)) as connection:
        if user_id is None:
            row = connection.execute(
                "SELECT password_hash FROM security_settings WHERE id = 1"
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT password_hash FROM user_security_settings WHERE user_id = ?",
                (user_id,),
            ).fetchone()
    return row["password_hash"] if row is not None else None


def get_security_password_version(
    database_path: str | Path = DATABASE_PATH,
    *,
    user_id: int | None = None,
) -> str | None:
    with closing(get_connection(database_path)) as connection:
        if user_id is None:
            row = connection.execute(
                "SELECT password_version FROM security_settings WHERE id = 1"
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT password_version FROM user_security_settings WHERE user_id = ?",
                (user_id,),
            ).fetchone()
    return row["password_version"] if row is not None else None


def create_security_setting(
    password_hash: str,
    database_path: str | Path = DATABASE_PATH,
    *,
    user_id: int | None = None,
) -> bool:
    with closing(get_connection(database_path)) as connection, connection:
        password_version = secrets.token_urlsafe(32)
        updated_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        if user_id is None:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO security_settings
                    (id, password_hash, password_version, updated_at)
                VALUES (1, ?, ?, ?)
                """,
                (password_hash, password_version, updated_at),
            )
        else:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO user_security_settings
                    (user_id, password_hash, password_version, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, password_hash, password_version, updated_at),
            )
        return cursor.rowcount == 1


def update_security_password_hash(
    password_hash: str,
    database_path: str | Path = DATABASE_PATH,
    *,
    user_id: int | None = None,
) -> None:
    with closing(get_connection(database_path)) as connection, connection:
        if user_id is None:
            connection.execute("DELETE FROM private_sessions")
            connection.execute(
                """
                UPDATE security_settings
                SET password_hash = ?, password_version = ?, updated_at = ?
                WHERE id = 1
                """,
                (
                    password_hash,
                    secrets.token_urlsafe(32),
                    datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                ),
            )
        else:
            connection.execute(
                "DELETE FROM private_sessions WHERE user_id = ?",
                (user_id,),
            )
            connection.execute(
                """
                UPDATE user_security_settings
                SET password_hash = ?, password_version = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    password_hash,
                    secrets.token_urlsafe(32),
                    datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                    user_id,
                ),
            )


def create_private_session(
    session_id: str,
    browser_id: str,
    password_version: str,
    expires_at: float,
    database_path: str | Path = DATABASE_PATH,
) -> bool:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO private_sessions
                (session_id, user_id, browser_id, password_version, expires_at)
            SELECT ?, NULL, ?, ?, ?
            WHERE EXISTS (
                SELECT 1 FROM security_settings
                WHERE id = 1 AND password_version = ?
            )
            """,
            (session_id, browser_id, password_version, expires_at, password_version),
        )
        return cursor.rowcount == 1


def refresh_private_session(
    session_id: str,
    browser_id: str,
    password_version: str,
    now: float,
    expires_at: float,
    database_path: str | Path = DATABASE_PATH,
) -> bool:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE private_sessions
            SET expires_at = ?
            WHERE session_id = ? AND browser_id = ? AND user_id IS NULL
                AND password_version = ? AND expires_at > ?
                AND EXISTS (
                    SELECT 1 FROM security_settings
                    WHERE id = 1 AND password_version = ?
                )
            """,
            (
                expires_at,
                session_id,
                browser_id,
                password_version,
                now,
                password_version,
            ),
        )
        return cursor.rowcount == 1


def revoke_private_session(
    session_id: str,
    browser_id: str,
    database_path: str | Path = DATABASE_PATH,
) -> None:
    with closing(get_connection(database_path)) as connection, connection:
        connection.execute(
            "DELETE FROM private_sessions WHERE session_id = ? AND browser_id = ?",
            (session_id, browser_id),
        )


def _note_dict(row: sqlite3.Row) -> dict[str, Any]:
    note = dict(row)
    note.pop("user_id", None)
    note.pop("browser_id", None)
    for field in (
        "is_favorite",
        "is_pinned",
        "is_archived",
        "is_deleted",
        "is_private",
    ):
        note[field] = bool(note[field])
    return note


def _reminder_dict(row: sqlite3.Row) -> dict[str, Any]:
    reminder = dict(row)
    reminder.pop("user_id", None)
    reminder.pop("browser_id", None)
    reminder["notified"] = bool(reminder["notified"])
    return reminder


def list_notes(
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
    search: str = "",
    category: str | None = None,
    priority: str | None = None,
    favorite: bool | None = None,
    view: str = "all",
    sort: str = "newest",
    is_private: bool = False,
) -> list[dict[str, Any]]:
    conditions: list[str] = ["browser_id = ?", "is_private = ?"]
    values: list[Any] = [browser_id, int(is_private)]

    if view == "archive":
        conditions.append("is_archived = 1 AND is_deleted = 0")
    elif view == "trash":
        conditions.append("is_deleted = 1")
    elif view == "favorites":
        conditions.append("is_favorite = 1 AND is_archived = 0 AND is_deleted = 0")
    elif view == "pinned":
        conditions.append("is_pinned = 1 AND is_archived = 0 AND is_deleted = 0")
    else:
        conditions.append("is_archived = 0 AND is_deleted = 0")

    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append("(title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')")
        values.extend((f"%{escaped}%", f"%{escaped}%"))
    if category is not None:
        conditions.append("category = ?")
        values.append(category)
    if priority is not None:
        conditions.append("priority = ?")
        values.append(priority)
    if favorite is not None:
        conditions.append("is_favorite = ?")
        values.append(int(favorite))

    where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    order = "ASC" if sort == "oldest" else "DESC"
    with closing(get_connection(database_path)) as connection:
        rows = connection.execute(
            f"SELECT * FROM notes{where_clause} ORDER BY created_at {order}, id {order}",
            values,
        ).fetchall()
    return [_note_dict(row) for row in rows]


def count_private_notes(
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> int:
    with closing(get_connection(database_path)) as connection:
        row = connection.execute(
            "SELECT COUNT(*) FROM notes WHERE browser_id = ? AND is_private = 1",
            (browser_id,),
        ).fetchone()
    return int(row[0])


def export_notes(
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> list[dict[str, Any]]:
    with closing(get_connection(database_path)) as connection:
        note_rows = connection.execute(
            "SELECT * FROM notes WHERE browser_id = ? ORDER BY created_at, id",
            (browser_id,),
        ).fetchall()
        reminder_rows = connection.execute(
            """
            SELECT r.*
            FROM reminders AS r
            JOIN notes AS n ON n.id = r.note_id
            WHERE r.browser_id = ? AND n.browser_id = ?
            ORDER BY r.reminder_date, r.reminder_time, r.id
            """,
            (browser_id, browser_id),
        ).fetchall()

    notes = [_note_dict(row) for row in note_rows]
    notes_by_id = {note["id"]: note for note in notes}
    for note in notes:
        note["reminders"] = []
    for row in reminder_rows:
        reminder = _reminder_dict(row)
        note = notes_by_id.get(reminder["note_id"])
        if note is not None:
            note["reminders"].append(reminder)
    return notes


def preview_note_import(
    notes: list[dict[str, Any]],
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> set[int]:
    duplicates: set[int] = set()
    with closing(get_connection(database_path)) as connection:
        for note in notes:
            source_note_id = note["id"]
            imported = connection.execute(
                """
                SELECT 1 FROM note_imports
                WHERE browser_id = ? AND source_note_id = ?
                """,
                (browser_id, source_note_id),
            ).fetchone()
            existing = connection.execute(
                "SELECT 1 FROM notes WHERE id = ? AND browser_id = ?",
                (source_note_id, browser_id),
            ).fetchone()
            if imported is not None or existing is not None:
                duplicates.add(source_note_id)
    return duplicates


def import_notes(
    notes: list[dict[str, Any]],
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, int]:
    imported = 0
    skipped = 0
    imported_reminders = 0
    imported_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(get_connection(database_path)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            for note in notes:
                source_note_id = note["id"]
                already_imported = connection.execute(
                    """
                    SELECT 1 FROM note_imports
                    WHERE browser_id = ? AND source_note_id = ?
                    """,
                    (browser_id, source_note_id),
                ).fetchone()
                existing = connection.execute(
                    "SELECT id FROM notes WHERE id = ? AND browser_id = ?",
                    (source_note_id, browser_id),
                ).fetchone()
                if already_imported is not None or existing is not None:
                    if already_imported is None and existing is not None:
                        connection.execute(
                            """
                            INSERT INTO note_imports
                                (browser_id, source_note_id, note_id, imported_at)
                            VALUES (?, ?, ?, ?)
                            """,
                            (browser_id, source_note_id, existing["id"], imported_at),
                        )
                    skipped += 1
                    continue

                cursor = connection.execute(
                    """
                    INSERT INTO notes
                        (user_id, browser_id, title, content, category, priority,
                         is_favorite, is_pinned, is_archived, is_deleted, is_private,
                         created_at, updated_at)
                    VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        browser_id,
                        note["title"],
                        note["content"],
                        note["category"],
                        note["priority"],
                        int(note["is_favorite"]),
                        int(note["is_pinned"]),
                        int(note["is_archived"]),
                        int(note["is_deleted"]),
                        int(note["is_private"]),
                        note["created_at"],
                        note["updated_at"],
                    ),
                )
                note_id = cursor.lastrowid
                connection.execute(
                    """
                    INSERT INTO note_imports
                        (browser_id, source_note_id, note_id, imported_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (browser_id, source_note_id, note_id, imported_at),
                )
                for reminder in note["reminders"]:
                    connection.execute(
                        """
                        INSERT INTO reminders
                            (user_id, browser_id, note_id, reminder_description,
                             reminder_date, reminder_time, status, notified, created_at)
                        VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            browser_id,
                            note_id,
                            reminder["reminder_description"],
                            reminder["reminder_date"],
                            reminder["reminder_time"],
                            reminder["status"],
                            int(reminder["notified"]),
                            reminder["created_at"],
                        ),
                    )
                    imported_reminders += 1
                imported += 1
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    return {
        "imported": imported,
        "skipped": skipped,
        "reminders": imported_reminders,
    }


def get_note(
    note_id: int,
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM notes WHERE id = ? AND browser_id = ?",
            (note_id, browser_id),
        ).fetchone()
    return _note_dict(row) if row is not None else None


def create_note(
    data: dict[str, Any],
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO notes
                (user_id, browser_id, title, content, category, priority, is_favorite,
                 is_pinned, is_private, created_at, updated_at)
            VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                browser_id,
                data["title"],
                data["content"],
                data["category"],
                data["priority"],
                int(data["is_favorite"]),
                int(data.get("is_pinned", True)),
                int(data.get("is_private", False)),
                now,
                now,
            ),
        )
        note_id = cursor.lastrowid
    note = get_note(note_id, database_path, browser_id=browser_id)
    if note is None:
        raise sqlite3.DatabaseError("The note was created but could not be retrieved.")
    return note


def update_note(
    note_id: int,
    data: dict[str, Any],
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any] | None:
    fields = (
        "title",
        "content",
        "category",
        "priority",
        "is_favorite",
        "is_pinned",
        "is_archived",
        "is_deleted",
        "is_private",
    )
    updates = [(field, data[field]) for field in fields if field in data]
    if not updates:
        return get_note(note_id, database_path, browser_id=browser_id)

    assignments = ", ".join(f"{field} = ?" for field, _ in updates)
    boolean_fields = {
        "is_favorite",
        "is_pinned",
        "is_archived",
        "is_deleted",
        "is_private",
    }
    values = [int(value) if field in boolean_fields else value for field, value in updates]
    values.extend(
        (datetime.now(timezone.utc).isoformat(timespec="seconds"), note_id, browser_id)
    )
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            f"UPDATE notes SET {assignments}, updated_at = ? "
            "WHERE id = ? AND browser_id = ?",
            values,
        )
        if cursor.rowcount == 0:
            return None
    return get_note(note_id, database_path, browser_id=browser_id)


def delete_note(
    note_id: int,
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> bool:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            "UPDATE notes SET is_deleted = 1, updated_at = ? "
            "WHERE id = ? AND browser_id = ?",
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                note_id,
                browser_id,
            ),
        )
        return cursor.rowcount > 0


def permanently_delete_note(
    note_id: int,
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> bool:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            "DELETE FROM notes WHERE id = ? AND browser_id = ? AND is_deleted = 1",
            (note_id, browser_id),
        )
        return cursor.rowcount > 0


def clear_trash(
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
    is_private: bool = False,
) -> int:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            "DELETE FROM notes WHERE browser_id = ? AND is_deleted = 1 "
            "AND is_private = ?",
            (browser_id, int(is_private)),
        )
        return cursor.rowcount


def list_reminders(
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
    status: str | None = None,
    reminder_date: str | None = None,
) -> list[dict[str, Any]]:
    conditions = ["r.browser_id = ?", "n.browser_id = ?", "n.is_private = 0"]
    values: list[Any] = [browser_id, browser_id]
    if status is not None:
        conditions.append("r.status = ?")
        values.append(status)
    if reminder_date is not None:
        conditions.append("r.reminder_date = ?")
        values.append(reminder_date)
    where_clause = f" WHERE {' AND '.join(conditions)}"
    with closing(get_connection(database_path)) as connection:
        rows = connection.execute(
            f"""
            SELECT r.*, n.title AS note_title
            FROM reminders AS r
            JOIN notes AS n ON n.id = r.note_id
            """
            + where_clause
            + " ORDER BY r.reminder_date, r.reminder_time, r.id",
            values,
        ).fetchall()
    return [_reminder_dict(row) for row in rows]


def get_reminder(
    reminder_id: int,
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection:
        row = connection.execute(
            """
            SELECT r.*, n.title AS note_title
            FROM reminders AS r
            JOIN notes AS n ON n.id = r.note_id
            WHERE r.id = ? AND r.browser_id = ? AND n.browser_id = ?
                AND n.is_private = 0
            """,
            (reminder_id, browser_id, browser_id),
        ).fetchone()
    return _reminder_dict(row) if row is not None else None


def create_reminder(
    data: dict[str, Any],
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any] | None:
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            """
            INSERT INTO reminders
                (user_id, browser_id, note_id, reminder_description, reminder_date,
                 reminder_time, created_at)
            SELECT NULL, ?, n.id, ?, ?, ?, ?
            FROM notes AS n
            WHERE n.id = ? AND n.browser_id = ?
                AND n.is_private = 0 AND n.is_deleted = 0
            """,
            (
                browser_id,
                data["reminder_description"],
                data["reminder_date"],
                data["reminder_time"],
                created_at,
                data["note_id"],
                browser_id,
            ),
        )
        if cursor.rowcount == 0:
            return None
        reminder_id = cursor.lastrowid
    reminder = get_reminder(reminder_id, database_path, browser_id=browser_id)
    if reminder is None:
        raise sqlite3.DatabaseError("The reminder was created but could not be retrieved.")
    return reminder


def update_reminder(
    reminder_id: int,
    data: dict[str, Any],
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            """
            UPDATE reminders
            SET note_id = ?, reminder_description = ?, reminder_date = ?,
                reminder_time = ?, status = 'Pending', notified = 0
            WHERE id = ? AND browser_id = ? AND EXISTS (
                SELECT 1 FROM notes
                WHERE id = ? AND browser_id = ? AND is_private = 0 AND is_deleted = 0
            )
            """,
            (
                data["note_id"],
                data["reminder_description"],
                data["reminder_date"],
                data["reminder_time"],
                reminder_id,
                browser_id,
                data["note_id"],
                browser_id,
            ),
        )
        if cursor.rowcount == 0:
            return None
    return get_reminder(reminder_id, database_path, browser_id=browser_id)


def complete_reminder(
    reminder_id: int,
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> dict[str, Any] | None:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            "UPDATE reminders SET status = 'Completed' "
            "WHERE id = ? AND browser_id = ?",
            (reminder_id, browser_id),
        )
        if cursor.rowcount == 0:
            return None
    return get_reminder(reminder_id, database_path, browser_id=browser_id)


def delete_reminder(
    reminder_id: int,
    database_path: str | Path = DATABASE_PATH,
    *,
    browser_id: str,
) -> bool:
    with closing(get_connection(database_path)) as connection, connection:
        cursor = connection.execute(
            "DELETE FROM reminders WHERE id = ? AND browser_id = ?",
            (reminder_id, browser_id),
        )
        return cursor.rowcount > 0


def claim_due_reminders(
    browser_id: str,
    database_path: str | Path = DATABASE_PATH,
) -> list[dict[str, Any]]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with closing(get_connection(database_path)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            """
            SELECT r.*, n.title AS note_title
            FROM reminders AS r
            JOIN notes AS n ON n.id = r.note_id
            WHERE r.browser_id = ? AND n.browser_id = ? AND n.is_private = 0
                AND r.status = 'Pending' AND r.notified = 0
                AND r.reminder_date || ' ' || r.reminder_time <= ?
            ORDER BY r.reminder_date, r.reminder_time, r.id
            """,
            (browser_id, browser_id, now),
        ).fetchall()
        if rows:
            connection.executemany(
                "UPDATE reminders SET notified = 1 WHERE id = ? AND browser_id = ?",
                [(row["id"], browser_id) for row in rows],
            )
        connection.commit()
    claimed = [_reminder_dict(row) for row in rows]
    for reminder in claimed:
        reminder["notified"] = True
    return claimed
