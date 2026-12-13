import hashlib
import json
import sqlite3
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from flask import Flask, g, jsonify, render_template, request, send_from_directory, session
from flask_cors import CORS
from flask.sessions import SessionInterface, SessionMixin
from werkzeug.datastructures import CallbackDict
from werkzeug.security import check_password_hash, generate_password_hash

import database


CATEGORIES = ("Personal", "College", "Work", "Ideas", "Reminders", "Others")
PRIORITIES = ("Low", "Medium", "High")
NOTE_VIEWS = ("all", "favorites", "pinned", "archive", "trash")
REMINDER_STATUSES = ("Pending", "Completed")
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_NOTES = 1000
MAX_IMPORT_REMINDERS = 5000


class ServerSideSession(CallbackDict, SessionMixin):
    def __init__(
        self,
        initial: dict[str, Any] | None = None,
        *,
        sid: str,
        new: bool = False,
    ) -> None:
        def mark_modified(_: dict[str, Any]) -> None:
            self.modified = True

        super().__init__(initial, mark_modified)
        self.sid = sid
        self.new = new
        self.modified = False


class SQLiteSessionInterface(SessionInterface):
    def open_session(self, app: Flask, req: Any) -> ServerSideSession:
        session_id = req.cookies.get(self.get_cookie_name(app))
        if isinstance(session_id, str) and len(session_id) <= 128:
            stored = database.load_server_session(
                session_id, app.config["DATABASE"]
            )
            if stored is not None and stored["expires_at"] > time.time():
                try:
                    data = json.loads(stored["data_json"])
                except (TypeError, json.JSONDecodeError):
                    data = None
                if isinstance(data, dict):
                    return ServerSideSession(data, sid=session_id)
            if stored is not None:
                database.delete_server_session(
                    session_id, app.config["DATABASE"]
                )
        return ServerSideSession(sid=secrets.token_urlsafe(32), new=True)

    def save_session(
        self,
        app: Flask,
        current_session: ServerSideSession,
        response: Any,
    ) -> None:
        cookie_name = self.get_cookie_name(app)
        if not current_session:
            if current_session.modified:
                database.delete_server_session(
                    current_session.sid, app.config["DATABASE"]
                )
                response.delete_cookie(
                    cookie_name,
                    httponly=self.get_cookie_httponly(app),
                    secure=self.get_cookie_secure(app),
                    samesite=self.get_cookie_samesite(app),
                    domain=self.get_cookie_domain(app),
                    path=self.get_cookie_path(app),
                )
            return

        data = dict(current_session)
        response.vary.add("Cookie")
        expires_at = time.time() + app.permanent_session_lifetime.total_seconds()
        database.save_server_session(
            current_session.sid,
            None,
            data,
            expires_at,
            app.config["DATABASE"],
        )
        if current_session.modified or current_session.new:
            response.set_cookie(
                cookie_name,
                current_session.sid,
                expires=self.get_expiration_time(app, current_session),
                httponly=self.get_cookie_httponly(app),
                secure=self.get_cookie_secure(app),
                samesite=self.get_cookie_samesite(app),
                domain=self.get_cookie_domain(app),
                path=self.get_cookie_path(app),
            )


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app_environment = os.environ.get("APP_ENV", "development").lower()
    secret_key = os.environ.get("FLASK_SECRET_KEY")
    secure_cookie = os.environ.get("SESSION_COOKIE_SECURE", "").lower() == "true"
    if app_environment == "production" and (not secret_key or not secure_cookie):
        raise RuntimeError(
            "Production requires FLASK_SECRET_KEY and SESSION_COOKIE_SECURE=true."
        )
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "QUICK_NOTE_DATABASE", str(database.DATABASE_PATH)
        ),
        SECRET_KEY=secret_key or secrets.token_hex(32),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        PRIVATE_SESSION_LIFETIME=timedelta(minutes=15),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=secure_cookie,
        SESSION_COOKIE_NAME="quick_note_session",
        DEVICE_COOKIE_NAME="quick_note_device",
        DEVICE_COOKIE_MAX_AGE=400 * 24 * 60 * 60,
        SESSION_REFRESH_EACH_REQUEST=False,
        PRIVATE_SESSION_CLOCK=time.time,
    )
    if test_config:
        app.config.update(test_config)

    database.initialize_database(app.config["DATABASE"])
    app.session_interface = SQLiteSessionInterface()
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": ["http://127.0.0.1:5000", "http://localhost:5000"]
            }
        },
    )

    @app.before_request
    def validate_api_request():
        device_token = request.cookies.get(app.config["DEVICE_COOKIE_NAME"], "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", device_token):
            device_token = secrets.token_urlsafe(32)
            g.issue_device_cookie = True
        else:
            g.issue_device_cookie = False
        g.device_token = device_token
        g.browser_id = hashlib.sha256(device_token.encode("ascii")).hexdigest()

        if not request.path.startswith("/api/"):
            return None

        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            expected_token = session.get("csrf_token")
            supplied_token = request.headers.get("X-CSRF-Token", "")
            if (
                not isinstance(expected_token, str)
                or not supplied_token
                or not secrets.compare_digest(expected_token, supplied_token)
            ):
                return jsonify(error="CSRF validation failed."), 400
        return None

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/static/<path:filename>")
    def static_asset(filename: str):
        return send_from_directory(
            os.path.join(app.root_path, "public", "static"), filename
        )

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(
            os.path.join(app.root_path, "public", "static"),
            "favicon.svg",
            mimetype="image/svg+xml",
        )

    @app.get("/api/csrf-token")
    def get_csrf_token():
        csrf_token = session.get("csrf_token")
        if not isinstance(csrf_token, str):
            csrf_token = secrets.token_urlsafe(32)
            session["csrf_token"] = csrf_token
        return jsonify(csrf_token=csrf_token)

    def private_session_now() -> float:
        return app.config["PRIVATE_SESSION_CLOCK"]()

    def clear_private_session() -> None:
        private_session_id = session.get("private_notes_session_id")
        if isinstance(private_session_id, str):
            database.revoke_private_session(
                private_session_id,
                g.browser_id,
                app.config["DATABASE"],
            )
        for key in (
            "private_notes_unlocked",
            "private_notes_session_id",
            "private_notes_password_version",
            "private_notes_expires_at",
        ):
            session.pop(key, None)

    def private_access_granted() -> bool:
        private_session_id = session.get("private_notes_session_id")
        password_version = session.get("private_notes_password_version")
        if not session.get("private_notes_unlocked") or not isinstance(
            private_session_id, str
        ) or not isinstance(password_version, str):
            clear_private_session()
            return False
        now = private_session_now()
        expires_at = now + app.config["PRIVATE_SESSION_LIFETIME"].total_seconds()
        if not database.refresh_private_session(
            private_session_id,
            g.browser_id,
            password_version,
            now,
            expires_at,
            app.config["DATABASE"],
        ):
            clear_private_session()
            return False
        session["private_notes_expires_at"] = expires_at
        return True

    def unlock_private_session() -> None:
        previous_session_id = session.get("private_notes_session_id")
        if isinstance(previous_session_id, str):
            database.revoke_private_session(
                previous_session_id,
                g.browser_id,
                app.config["DATABASE"],
            )
        for key in (
            "private_notes_unlocked",
            "private_notes_session_id",
            "private_notes_password_version",
            "private_notes_expires_at",
        ):
            session.pop(key, None)
        now = private_session_now()
        expires_at = now + app.config["PRIVATE_SESSION_LIFETIME"].total_seconds()
        password_version = database.get_security_password_version(app.config["DATABASE"])
        private_session_id = secrets.token_urlsafe(32)
        if password_version is None or not database.create_private_session(
            private_session_id,
            g.browser_id,
            password_version,
            expires_at,
            app.config["DATABASE"],
        ):
            raise sqlite3.DatabaseError("Could not establish a private notes session.")
        session.permanent = True
        session["private_notes_unlocked"] = True
        session["private_notes_session_id"] = private_session_id
        session["private_notes_password_version"] = password_version
        session["private_notes_expires_at"] = expires_at

    @app.after_request
    def include_private_session_expiry(response):
        if getattr(g, "issue_device_cookie", False):
            response.set_cookie(
                app.config["DEVICE_COOKIE_NAME"],
                g.device_token,
                max_age=app.config["DEVICE_COOKIE_MAX_AGE"],
                httponly=True,
                secure=app.config["SESSION_COOKIE_SECURE"],
                samesite="Lax",
                path="/",
            )
            response.vary.add("Cookie")
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if session.get("private_notes_unlocked"):
            expires_at = session.get("private_notes_expires_at")
            if isinstance(expires_at, (int, float)):
                response.headers["X-Private-Session-Expires-In"] = str(
                    max(0, expires_at - private_session_now())
                )
        return response

    @app.get("/api/security/status")
    def security_status():
        configured = database.get_security_password_hash(app.config["DATABASE"]) is not None
        unlocked = configured and private_access_granted()
        return jsonify(
            configured=configured,
            unlocked=unlocked,
            expires_in=max(
                0,
                session.get("private_notes_expires_at", 0) - private_session_now(),
            ) if unlocked else 0,
        )

    @app.post("/api/security/password")
    def set_security_password():
        data = request.get_json(silent=True)
        password, error = _validated_security_password(data)
        if error or password is None:
            return jsonify(error=error), 400
        if data.get("confirm_password") != password:
            return jsonify(error="Security passwords do not match."), 400
        password_hash = generate_password_hash(password)
        if not database.create_security_setting(
            password_hash,
            app.config["DATABASE"],
        ):
            return jsonify(error="A security password has already been set."), 409
        unlock_private_session()
        return jsonify(success=True, unlocked=True, expires_in=900), 201

    @app.post("/api/security/verify")
    def verify_security_password():
        data = request.get_json(silent=True)
        password = data.get("password") if isinstance(data, dict) else None
        password_hash = database.get_security_password_hash(app.config["DATABASE"])
        if password_hash is None:
            return jsonify(error="Set a security password before unlocking private notes."), 409
        if not isinstance(password, str) or len(password) > 256:
            return jsonify(error="Enter a valid security password."), 400
        if not check_password_hash(password_hash, password):
            clear_private_session()
            return jsonify(error="Incorrect security password."), 401
        unlock_private_session()
        return jsonify(success=True, unlocked=True, expires_in=900)

    @app.post("/api/security/password/change")
    def change_security_password():
        if not private_access_granted():
            return jsonify(error="Unlock private notes before changing the password."), 401
        data = request.get_json(silent=True)
        current_password = data.get("current_password") if isinstance(data, dict) else None
        new_password, error = _validated_security_password(data, field="new_password")
        if error or new_password is None:
            return jsonify(error=error), 400
        if not isinstance(data, dict) or data.get("confirm_password") != new_password:
            return jsonify(error="Security passwords do not match."), 400
        password_hash = database.get_security_password_hash(app.config["DATABASE"])
        if (
            not isinstance(current_password, str)
            or password_hash is None
            or not check_password_hash(password_hash, current_password)
        ):
            return jsonify(error="Current security password is incorrect."), 401
        database.update_security_password_hash(
            generate_password_hash(new_password),
            app.config["DATABASE"],
        )
        unlock_private_session()
        return jsonify(success=True, unlocked=True, expires_in=900)

    @app.post("/api/security/lock")
    def lock_private_notes():
        clear_private_session()
        return jsonify(success=True, unlocked=False)

    @app.get("/api/private/notes")
    def get_private_notes():
        if not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        notes = database.list_notes(
            app.config["DATABASE"],
            browser_id=g.browser_id,
            search=request.args.get("search", "").strip(),
            category=request.args.get("category") or None,
            priority=request.args.get("priority") or None,
            favorite=(
                None
                if request.args.get("favorite") is None
                else request.args.get("favorite") == "true"
            ),
            view=request.args.get("view", "all"),
            sort=request.args.get("sort", "newest"),
            is_private=True,
        )
        return jsonify(notes=notes)

    @app.delete("/api/private/notes/trash")
    def clear_private_trash():
        if not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        deleted = database.clear_trash(
            app.config["DATABASE"],
            browser_id=g.browser_id,
            is_private=True,
        )
        return jsonify(success=True, deleted=deleted)

    @app.post("/api/private/notes")
    def create_private_note():
        if not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        data, error = _validated_note(request.get_json(silent=True))
        if error or data is None:
            return jsonify(error=error), 400
        data["is_private"] = True
        return jsonify(
            note=database.create_note(
                data, app.config["DATABASE"], browser_id=g.browser_id
            )
        ), 201

    @app.put("/api/private/notes/<int:note_id>")
    def replace_private_note(note_id: int):
        if not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is None or not current["is_private"]:
            return jsonify(error="Private note not found."), 404
        incoming = request.get_json(silent=True)
        if isinstance(incoming, dict):
            payload = {
                field: current[field]
                for field in (
                    "category",
                    "priority",
                    "is_favorite",
                    "is_pinned",
                )
            }
            payload.update(incoming)
        else:
            payload = incoming
        data, error = _validated_note(payload)
        if error or data is None:
            return jsonify(error=error), 400
        note = database.update_note(
            note_id, data, app.config["DATABASE"], browser_id=g.browser_id
        )
        return jsonify(note=note)

    @app.delete("/api/private/notes/<int:note_id>")
    def delete_private_note(note_id: int):
        if not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is None or not current["is_private"]:
            return jsonify(error="Private note not found."), 404
        database.delete_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        return jsonify(success=True)

    @app.get("/api/notes/export")
    def export_notes_backup():
        if (
            database.count_private_notes(
                app.config["DATABASE"], browser_id=g.browser_id
            )
            and not private_access_granted()
        ):
            return jsonify(
                error="Unlock private notes before exporting the complete backup.",
                code="private_notes_locked",
            ), 401

        backup = {
            "format": "quick-note-backup",
            "version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "notes": database.export_notes(
                app.config["DATABASE"], browser_id=g.browser_id
            ),
        }
        response = app.response_class(
            json.dumps(backup, ensure_ascii=False, indent=2),
            mimetype="application/json",
        )
        response.headers["Content-Disposition"] = (
            'attachment; filename="quick_notes_backup.json"'
        )
        return response

    def validated_import_request():
        raw_data = request.get_data(cache=True)
        if len(raw_data) > MAX_IMPORT_BYTES:
            return None, "Backup files must be 5 MB or smaller.", 413
        try:
            backup = json.loads(raw_data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "The selected file is not valid JSON.", 400
        notes, error = _validated_import_backup(backup)
        if error:
            return None, error, 400
        return notes, None, 200

    @app.post("/api/notes/import/preview")
    def preview_notes_import():
        imported_notes, error, status = validated_import_request()
        if error or imported_notes is None:
            return jsonify(error=error), status
        duplicates = database.preview_note_import(
            imported_notes,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        importable_notes = [
            note for note in imported_notes if note["id"] not in duplicates
        ]
        return jsonify(
            total=len(imported_notes),
            will_import=len(importable_notes),
            duplicates=len(duplicates),
            private_notes=sum(note["is_private"] for note in importable_notes),
            reminders=sum(len(note["reminders"]) for note in importable_notes),
        )

    @app.post("/api/notes/import")
    def import_notes_backup():
        imported_notes, error, status = validated_import_request()
        if error or imported_notes is None:
            return jsonify(error=error), status
        duplicates = database.preview_note_import(
            imported_notes,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        if any(
            note["is_private"] and note["id"] not in duplicates
            for note in imported_notes
        ) and not private_access_granted():
            return jsonify(
                error="Unlock private notes before restoring private notes.",
                code="private_notes_locked",
            ), 401
        result = database.import_notes(
            imported_notes,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        return jsonify(success=True, **result)

    @app.get("/api/notes")
    def get_notes():
        category = request.args.get("category") or None
        priority = request.args.get("priority") or None
        favorite_arg = request.args.get("favorite")
        view = request.args.get("view", "all")
        sort = request.args.get("sort", "newest")

        if view not in NOTE_VIEWS:
            return jsonify(error="Invalid note view."), 400
        if category is not None and category not in CATEGORIES:
            return jsonify(error="Invalid category."), 400
        if priority is not None and priority not in PRIORITIES:
            return jsonify(error="Invalid priority."), 400
        if sort not in ("newest", "oldest"):
            return jsonify(error="Sort must be 'newest' or 'oldest'."), 400
        if favorite_arg not in (None, "true", "false"):
            return jsonify(error="Favorite must be 'true' or 'false'."), 400

        notes = database.list_notes(
            app.config["DATABASE"],
            browser_id=g.browser_id,
            search=request.args.get("search", "").strip(),
            category=category,
            priority=priority,
            favorite=None if favorite_arg is None else favorite_arg == "true",
            view=view,
            sort=sort,
        )
        return jsonify(notes=notes)

    @app.post("/api/notes")
    def create_note():
        data, error = _validated_note(request.get_json(silent=True))
        if error or data is None:
            return jsonify(error=error), 400
        return jsonify(
            note=database.create_note(
                data, app.config["DATABASE"], browser_id=g.browser_id
            )
        ), 201

    @app.put("/api/notes/<int:note_id>")
    def replace_note(note_id: int):
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is not None and current["is_private"] and not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        data, error = _validated_note(request.get_json(silent=True))
        if error or data is None:
            return jsonify(error=error), 400
        note = database.update_note(
            note_id, data, app.config["DATABASE"], browser_id=g.browser_id
        )
        if note is None:
            return jsonify(error="Note not found."), 404
        return jsonify(note=note)

    @app.patch("/api/notes/<int:note_id>")
    def patch_note(note_id: int):
        data = request.get_json(silent=True)
        allowed_fields = {"is_favorite", "is_pinned", "is_archived", "is_deleted"}
        if not isinstance(data, dict) or len(data) != 1 or not set(data) <= allowed_fields:
            return jsonify(error="Provide one supported note status field."), 400
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is not None and current["is_private"] and not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        field, value = next(iter(data.items()))
        if not isinstance(value, bool):
            return jsonify(error=f"{field} must be a boolean."), 400
        note = database.update_note(
            note_id, data, app.config["DATABASE"], browser_id=g.browser_id
        )
        if note is None:
            return jsonify(error="Note not found."), 404
        return jsonify(note=note)

    @app.patch("/api/notes/<int:note_id>/privacy")
    def set_note_privacy(note_id: int):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"is_private"}:
            return jsonify(error="Provide an is_private boolean."), 400
        is_private = data["is_private"]
        if not isinstance(is_private, bool):
            return jsonify(error="is_private must be a boolean."), 400
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is None:
            return jsonify(error="Note not found."), 404
        if (current["is_private"] or is_private) and not private_access_granted():
            return jsonify(error="Unlock private notes to change note privacy."), 401
        note = database.update_note(
            note_id,
            {"is_private": is_private},
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        return jsonify(note=note)

    @app.delete("/api/notes/<int:note_id>")
    def remove_note(note_id: int):
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is not None and current["is_private"] and not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        if not database.delete_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        ):
            return jsonify(error="Note not found."), 404
        return jsonify(success=True)

    @app.delete("/api/notes/trash")
    def clear_public_trash():
        deleted = database.clear_trash(
            app.config["DATABASE"], browser_id=g.browser_id
        )
        return jsonify(success=True, deleted=deleted)

    @app.delete("/api/notes/<int:note_id>/permanent")
    def permanently_remove_note(note_id: int):
        current = database.get_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        )
        if current is None:
            return jsonify(error="Note not found."), 404
        if current["is_private"] and not private_access_granted():
            return jsonify(error="Unlock private notes to continue."), 401
        if not current["is_deleted"]:
            return jsonify(error="Move the note to Trash before permanently deleting it."), 409
        if not database.permanently_delete_note(
            note_id, app.config["DATABASE"], browser_id=g.browser_id
        ):
            return jsonify(error="Note not found in Trash."), 404
        return jsonify(success=True)

    @app.errorhandler(sqlite3.Error)
    def handle_database_error(error: sqlite3.Error):
        app.logger.error("SQLite operation failed: %s", error)
        return jsonify(error="The notes database could not complete the request."), 500

    @app.get("/api/reminders/due")
    def get_due_reminders():
        return jsonify(
            reminders=database.claim_due_reminders(
                g.browser_id, app.config["DATABASE"]
            )
        )

    @app.get("/api/reminders")
    def get_reminders():
        status = request.args.get("status") or None
        reminder_date = request.args.get("date") or None
        if status is not None and status not in REMINDER_STATUSES:
            return jsonify(error="Status must be 'Pending' or 'Completed'."), 400
        if reminder_date is not None:
            try:
                parsed_date = datetime.strptime(reminder_date, "%Y-%m-%d")
            except ValueError:
                return jsonify(error="Date must use YYYY-MM-DD format."), 400
            if parsed_date.strftime("%Y-%m-%d") != reminder_date:
                return jsonify(error="Date must use YYYY-MM-DD format."), 400

        reminders = database.list_reminders(
            app.config["DATABASE"],
            browser_id=g.browser_id,
            status=status,
            reminder_date=reminder_date,
        )
        return jsonify(reminders=reminders)

    @app.post("/api/reminders")
    def create_reminder():
        data, error = _validated_reminder(
            request.get_json(silent=True),
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        if error or data is None:
            return jsonify(error=error), 400
        reminder = database.create_reminder(
            data,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        if reminder is None:
            return jsonify(
                error="Choose an existing note that is not in the trash."
            ), 400
        return jsonify(reminder=reminder), 201

    @app.put("/api/reminders/<int:reminder_id>")
    def replace_reminder(reminder_id: int):
        data, error = _validated_reminder(
            request.get_json(silent=True),
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        if error or data is None:
            return jsonify(error=error), 400
        reminder = database.update_reminder(
            reminder_id,
            data,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        if reminder is None:
            return jsonify(error="Reminder not found."), 404
        return jsonify(reminder=reminder)

    @app.patch("/api/reminders/<int:reminder_id>/complete")
    def mark_reminder_complete(reminder_id: int):
        reminder = database.complete_reminder(
            reminder_id,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        )
        if reminder is None:
            return jsonify(error="Reminder not found."), 404
        return jsonify(reminder=reminder)

    @app.delete("/api/reminders/<int:reminder_id>")
    def remove_reminder(reminder_id: int):
        if not database.delete_reminder(
            reminder_id,
            app.config["DATABASE"],
            browser_id=g.browser_id,
        ):
            return jsonify(error="Reminder not found."), 404
        return jsonify(success=True)

    return app


def _validated_note(data: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(data, dict):
        return None, "A JSON object is required."

    title = data.get("title")
    content = data.get("content")
    category = data.get("category", "Personal")
    priority = data.get("priority", "Medium")
    is_favorite = data.get("is_favorite", False)
    is_pinned = data.get("is_pinned", True)

    if not isinstance(title, str) or not title.strip():
        return None, "Title is required."
    if not isinstance(content, str) or not content.strip():
        return None, "Content is required."
    if category not in CATEGORIES:
        return None, "Invalid category."
    if priority not in PRIORITIES:
        return None, "Invalid priority."
    if not isinstance(is_favorite, bool):
        return None, "is_favorite must be a boolean."
    if not isinstance(is_pinned, bool):
        return None, "is_pinned must be a boolean."

    return {
        "title": title.strip(),
        "content": content.strip(),
        "category": category,
        "priority": priority,
        "is_favorite": is_favorite,
        "is_pinned": is_pinned,
    }, None


def _validated_import_backup(
    backup: Any,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    if not isinstance(backup, dict):
        return None, "A backup JSON object is required."
    version = backup.get("version")
    if (
        backup.get("format") != "quick-note-backup"
        or not isinstance(version, int)
        or isinstance(version, bool)
        or version != 1
    ):
        return None, "This is not a supported MemoSpace backup."
    source_notes = backup.get("notes")
    if not isinstance(source_notes, list):
        return None, "The backup must contain a notes list."
    if len(source_notes) > MAX_IMPORT_NOTES:
        return None, f"A backup can contain at most {MAX_IMPORT_NOTES} notes."

    def validated_timestamp(
        value: Any,
        field: str,
        fallback: str,
    ) -> tuple[str | None, str | None]:
        if value is None:
            return fallback, None
        if not isinstance(value, str) or not value or len(value) > 64:
            return None, f"{field} must be a valid ISO timestamp."
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None, f"{field} must be a valid ISO timestamp."
        return value, None

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    validated_notes: list[dict[str, Any]] = []
    seen_note_ids: set[int] = set()
    reminder_total = 0
    for index, source_note in enumerate(source_notes):
        if not isinstance(source_note, dict):
            return None, f"Note {index + 1} must be a JSON object."
        source_id = source_note.get("id")
        if (
            not isinstance(source_id, int)
            or isinstance(source_id, bool)
            or source_id < 1
            or source_id > 2**63 - 1
        ):
            return None, f"Note {index + 1} has an invalid backup identifier."
        if source_id in seen_note_ids:
            return None, f"Note {index + 1} duplicates a backup identifier."
        seen_note_ids.add(source_id)

        note_data, error = _validated_note(source_note)
        if error or note_data is None:
            return None, f"Note {index + 1}: {error}"
        statuses: dict[str, bool] = {}
        for field in ("is_archived", "is_deleted", "is_private"):
            value = source_note.get(field, False)
            if not isinstance(value, bool):
                return None, f"Note {index + 1}: {field} must be a boolean."
            statuses[field] = value
        created_at, error = validated_timestamp(
            source_note.get("created_at"), f"Note {index + 1} created_at", now
        )
        if error or created_at is None:
            return None, error
        updated_at, error = validated_timestamp(
            source_note.get("updated_at"),
            f"Note {index + 1} updated_at",
            created_at,
        )
        if error or updated_at is None:
            return None, error

        source_reminders = source_note.get("reminders", [])
        if not isinstance(source_reminders, list):
            return None, f"Note {index + 1} reminders must be a list."
        reminder_total += len(source_reminders)
        if reminder_total > MAX_IMPORT_REMINDERS:
            return None, (
                f"A backup can contain at most {MAX_IMPORT_REMINDERS} reminders."
            )
        reminders: list[dict[str, Any]] = []
        for reminder_index, source_reminder in enumerate(source_reminders):
            reminder_label = (
                f"Note {index + 1} reminder {reminder_index + 1}"
            )
            if not isinstance(source_reminder, dict):
                return None, f"{reminder_label} must be a JSON object."
            description = source_reminder.get("reminder_description")
            reminder_date = source_reminder.get("reminder_date")
            reminder_time = source_reminder.get("reminder_time")
            if (
                not isinstance(description, str)
                or not description.strip()
                or len(description.strip()) > 500
            ):
                return None, f"{reminder_label} has an invalid description."
            if (
                not isinstance(reminder_date, str)
                or not isinstance(reminder_time, str)
            ):
                return None, f"{reminder_label} needs a date and time."
            try:
                reminder_at = datetime.strptime(
                    f"{reminder_date} {reminder_time}", "%Y-%m-%d %H:%M"
                )
            except ValueError:
                return None, f"{reminder_label} has an invalid date or time."
            if reminder_at.strftime("%Y-%m-%d %H:%M") != (
                f"{reminder_date} {reminder_time}"
            ):
                return None, f"{reminder_label} has an invalid date or time."
            status = source_reminder.get("status", "Pending")
            if status not in REMINDER_STATUSES:
                return None, f"{reminder_label} has an invalid status."
            notified = source_reminder.get("notified", False)
            if not isinstance(notified, bool):
                return None, f"{reminder_label} notified must be a boolean."
            reminder_created_at, error = validated_timestamp(
                source_reminder.get("created_at"),
                f"{reminder_label} created_at",
                created_at,
            )
            if error or reminder_created_at is None:
                return None, error
            reminders.append(
                {
                    "reminder_description": description.strip(),
                    "reminder_date": reminder_date,
                    "reminder_time": reminder_time,
                    "status": status,
                    "notified": notified,
                    "created_at": reminder_created_at,
                }
            )
        if statuses["is_private"] and reminders:
            return None, f"Note {index + 1}: private notes cannot have reminders."
        validated_notes.append(
            {
                "id": source_id,
                **note_data,
                **statuses,
                "created_at": created_at,
                "updated_at": updated_at,
                "reminders": reminders,
            }
        )
    return validated_notes, None


def _validated_security_password(
    data: Any,
    *,
    field: str = "password",
) -> tuple[str | None, str | None]:
    password = data.get(field) if isinstance(data, dict) else None
    if not isinstance(password, str) or len(password) < 8:
        return None, "Security password must be at least 8 characters."
    if len(password) > 256:
        return None, "Security password must be 256 characters or fewer."
    return password, None


def _validated_reminder(
    data: Any,
    database_path: str,
    *,
    browser_id: str,
) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(data, dict):
        return None, "A JSON object is required."

    note_id = data.get("note_id")
    description = data.get("reminder_description")
    reminder_date = data.get("reminder_date")
    reminder_time = data.get("reminder_time")

    if not isinstance(note_id, int) or isinstance(note_id, bool) or note_id < 1:
        return None, "A valid note_id is required."
    if not isinstance(description, str) or not description.strip():
        return None, "Reminder description is required."
    if len(description.strip()) > 500:
        return None, "Reminder description must be 500 characters or fewer."
    if not isinstance(reminder_date, str) or not isinstance(reminder_time, str):
        return None, "A reminder date and time are required."

    try:
        reminder_at = datetime.strptime(
            f"{reminder_date} {reminder_time}", "%Y-%m-%d %H:%M"
        )
    except ValueError:
        return None, "Enter a valid reminder date and time."
    if reminder_at.strftime("%Y-%m-%d %H:%M") != f"{reminder_date} {reminder_time}":
        return None, "Enter a valid reminder date and time."
    if reminder_at <= datetime.now():
        return None, "Reminder date and time must be in the future."

    note = database.get_note(note_id, database_path, browser_id=browser_id)
    if note is None or note["is_deleted"] or note["is_private"]:
        return None, "Choose an existing note that is not in the trash."

    return {
        "note_id": note_id,
        "reminder_description": description.strip(),
        "reminder_date": reminder_date,
        "reminder_time": reminder_time,
    }, None


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
