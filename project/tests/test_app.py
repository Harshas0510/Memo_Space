import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from app import create_app
from flask.testing import FlaskClient
import database


class CsrfTestClient(FlaskClient):
    def open(self, path=None, *args, **kwargs):
        method = kwargs.get("method", "GET").upper()
        if method not in {"GET", "HEAD", "OPTIONS"} and isinstance(path, str):
            with self.session_transaction() as current_session:
                token = current_session.get("csrf_token")
            if not token:
                self.get("/api/csrf-token")
                with self.session_transaction() as current_session:
                    token = current_session.get("csrf_token")
            headers = dict(kwargs.get("headers", {}))
            if token and "X-CSRF-Token" not in headers:
                headers["X-CSRF-Token"] = token
            if headers:
                kwargs["headers"] = headers
        return super().open(path, *args, **kwargs)


class QuickNotesApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "quick_notes.db"
        self.app = create_app({"TESTING": True, "DATABASE": str(self.database_path)})
        self.app.test_client_class = CsrfTestClient
        self.client = self.app.test_client()
        self.client.get("/api/csrf-token")

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_note(self, **overrides):
        payload = {
            "title": "Project idea",
            "content": "Write a quick note application",
            "category": "Ideas",
            "priority": "High",
            "is_favorite": False,
        }
        payload.update(overrides)
        return self.client.post(
            "/api/notes",
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_database_is_created_and_homepage_serves_frontend(self):
        self.assertTrue(self.database_path.exists())
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"MemoSpace", response.data)
        for view in (
            "home",
            "all",
            "favorites",
            "pinned",
            "private",
            "reminders",
            "archive",
            "trash",
        ):
            self.assertIn(f'data-view="{view}"'.encode(), response.data)
        self.assertIn(b'id="note-pinned"', response.data)
        self.assertIn(b'id="security-dialog"', response.data)
        self.assertIn(b'id="note-search"', response.data)
        self.assertIn(b'id="category-filter"', response.data)
        self.assertIn(b'id="priority-filter"', response.data)
        self.assertIn(b'id="theme-toggle"', response.data)
        static_response = self.client.get("/static/app.js")
        self.assertEqual(static_response.status_code, 200)
        static_response.close()

    def test_favicon_is_served(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/svg+xml")
        self.assertIn(b"<svg", response.data)
        response.close()

    def test_authentication_routes_are_removed_and_notes_are_device_isolated(self):
        response = self.client.get("/")
        self.assertNotIn(b'login-form', response.data)
        self.assertNotIn(b'logout-button', response.data)
        self.assertEqual(self.client.post("/api/auth/login").status_code, 404)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 404)
        self.assertEqual(self.client.post("/api/auth/register").status_code, 404)

        created = self.create_note(title="Device A note").json["note"]
        second_device = self.app.test_client()
        first_cookie = self.client.get_cookie("quick_note_device")
        second_device.get("/api/csrf-token")
        second_cookie = second_device.get_cookie("quick_note_device")
        self.assertIsNotNone(first_cookie)
        self.assertIsNotNone(second_cookie)
        self.assertNotEqual(first_cookie.value, second_cookie.value)
        self.assertTrue(first_cookie.http_only)
        with closing(sqlite3.connect(self.database_path)) as connection:
            owner_id = connection.execute(
                "SELECT browser_id FROM notes WHERE id = ?", (created["id"],)
            ).fetchone()[0]
        self.assertEqual(
            owner_id, hashlib.sha256(first_cookie.value.encode("ascii")).hexdigest()
        )
        self.assertNotEqual(owner_id, first_cookie.value)
        self.assertEqual(second_device.get("/api/notes").json["notes"], [])
        changed = second_device.put(
            f"/api/notes/{created['id']}",
            json={"title": "Updated from another device", "content": "Shared"},
        )
        self.assertEqual(changed.status_code, 404)
        self.assertEqual(second_device.delete(f"/api/notes/{created['id']}").status_code, 404)
        self.assertEqual(
            second_device.get("/api/notes?search=Device+A").json["notes"], []
        )
        second_note = second_device.post(
            "/api/notes",
            json={
                "title": "Device B note",
                "content": "Not visible on device A",
                "browser_id": first_cookie.value,
            },
        ).json["note"]
        self.assertEqual(
            [note["id"] for note in self.client.get("/api/notes").json["notes"]],
            [created["id"]],
        )
        self.assertEqual(
            [note["id"] for note in second_device.get("/api/notes").json["notes"]],
            [second_note["id"]],
        )

    def test_csrf_is_required_for_mutations(self):
        response = self.client.post(
            "/api/notes",
            headers={"X-CSRF-Token": "invalid-token"},
            json={"title": "Blocked", "content": "Missing valid CSRF"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/notes").json["notes"], [])

    def test_export_contains_note_statuses_and_reminder_details(self):
        created = self.create_note(
            title="Backup title",
            content="Backup content",
            category="Work",
            priority="High",
            is_favorite=True,
            is_pinned=False,
        ).json["note"]
        archived = self.client.patch(
            f"/api/notes/{created['id']}",
            json={"is_archived": True},
        )
        self.assertEqual(archived.status_code, 200)
        future = datetime.now() + timedelta(days=1)
        reminder_payload = {
            "note_id": created["id"],
            "reminder_description": "Review this note",
            "reminder_date": future.strftime("%Y-%m-%d"),
            "reminder_time": future.strftime("%H:%M"),
        }
        self.client.post("/api/reminders", json=reminder_payload)

        response = self.client.get("/api/notes/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIn(
            'filename="quick_notes_backup.json"',
            response.headers["Content-Disposition"],
        )
        backup = response.get_json()
        self.assertEqual(backup["format"], "quick-note-backup")
        self.assertEqual(len(backup["notes"]), 1)
        note = backup["notes"][0]
        self.assertEqual(note["title"], "Backup title")
        self.assertEqual(note["content"], "Backup content")
        self.assertEqual(note["category"], "Work")
        self.assertEqual(note["priority"], "High")
        self.assertEqual(note["created_at"], created["created_at"])
        self.assertEqual(note["updated_at"], archived.json["note"]["updated_at"])
        self.assertFalse(note["is_pinned"])
        self.assertTrue(note["is_favorite"])
        self.assertTrue(note["is_archived"])
        self.assertFalse(note["is_deleted"])
        self.assertFalse(note["is_private"])
        self.assertEqual(len(note["reminders"]), 1)
        self.assertEqual(
            note["reminders"][0]["reminder_description"], "Review this note"
        )
        self.assertEqual(note["reminders"][0]["reminder_date"], reminder_payload["reminder_date"])
        self.assertEqual(note["reminders"][0]["reminder_time"], reminder_payload["reminder_time"])
        for sensitive_field in (
            "password_hash",
            "csrf_token",
            "browser_id",
            "private_notes_session_id",
        ):
            self.assertNotIn(sensitive_field, response.get_data(as_text=True))

    def test_export_handles_empty_and_requires_private_unlock(self):
        empty_export = self.client.get("/api/notes/export")
        self.assertEqual(empty_export.status_code, 200)
        self.assertEqual(empty_export.json["notes"], [])

        password = "secure export password"
        self.assertEqual(
            self.client.post(
                "/api/security/password",
                json={"password": password, "confirm_password": password},
            ).status_code,
            201,
        )
        private_note = self.client.post(
            "/api/private/notes",
            json={"title": "Private backup", "content": "Protected content"},
        ).json["note"]
        self.client.post("/api/security/lock")

        locked_export = self.client.get("/api/notes/export")
        self.assertEqual(locked_export.status_code, 401)
        self.assertEqual(locked_export.json["code"], "private_notes_locked")
        self.assertNotIn("Protected content", locked_export.get_data(as_text=True))

        self.assertEqual(
            self.client.post(
                "/api/security/verify", json={"password": password}
            ).status_code,
            200,
        )
        unlocked_export = self.client.get("/api/notes/export")
        self.assertEqual(unlocked_export.status_code, 200)
        self.assertEqual(unlocked_export.json["notes"][0]["id"], private_note["id"])
        self.assertTrue(unlocked_export.json["notes"][0]["is_private"])

    def test_import_restores_notes_and_reminders_then_skips_duplicates(self):
        created = self.create_note(
            title="Portable note",
            content="Original content",
            category="Work",
            priority="High",
            is_favorite=True,
        ).json["note"]
        archived = self.client.patch(
            f"/api/notes/{created['id']}",
            json={"is_archived": True},
        ).json["note"]
        future = datetime.now() + timedelta(days=1)
        reminder = self.client.post(
            "/api/reminders",
            json={
                "note_id": created["id"],
                "reminder_description": "Portable reminder",
                "reminder_date": future.strftime("%Y-%m-%d"),
                "reminder_time": future.strftime("%H:%M"),
            },
        ).json["reminder"]
        self.client.patch(f"/api/reminders/{reminder['id']}/complete")
        backup = self.client.get("/api/notes/export").json
        backup["notes"][0]["browser_id"] = "untrusted-browser"
        backup["notes"][0]["user_id"] = 9999
        backup["security_settings"] = {"password_hash": "must-not-be-imported"}

        destination = self.app.test_client()
        preview = destination.post("/api/notes/import/preview", json=backup)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json["will_import"], 1)
        self.assertEqual(preview.json["duplicates"], 0)
        self.assertEqual(preview.json["private_notes"], 0)
        self.assertEqual(preview.json["reminders"], 1)

        result = destination.post("/api/notes/import", json=backup)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["imported"], 1)
        self.assertEqual(result.json["skipped"], 0)
        restored = destination.get("/api/notes?view=archive").json["notes"]
        self.assertEqual(len(restored), 1)
        imported_note = restored[0]
        self.assertNotEqual(imported_note["id"], created["id"])
        self.assertEqual(imported_note["title"], "Portable note")
        self.assertEqual(imported_note["content"], "Original content")
        self.assertEqual(imported_note["category"], "Work")
        self.assertEqual(imported_note["priority"], "High")
        self.assertEqual(imported_note["created_at"], created["created_at"])
        self.assertEqual(imported_note["updated_at"], archived["updated_at"])
        self.assertTrue(imported_note["is_favorite"])
        self.assertTrue(imported_note["is_archived"])
        self.assertFalse(imported_note["is_private"])
        restored_reminders = destination.get("/api/reminders").json["reminders"]
        self.assertEqual(len(restored_reminders), 1)
        self.assertEqual(
            restored_reminders[0]["reminder_description"], "Portable reminder"
        )
        self.assertEqual(restored_reminders[0]["status"], "Completed")
        self.assertEqual(
            database.get_security_password_hash(self.database_path), None
        )

        changed = destination.put(
            f"/api/notes/{imported_note['id']}",
            json={
                "title": "Local edit",
                "content": "Do not overwrite this",
                "category": "Work",
                "priority": "Low",
                "is_favorite": False,
                "is_pinned": False,
            },
        )
        self.assertEqual(changed.status_code, 200)
        duplicate_preview = destination.post(
            "/api/notes/import/preview", json=backup
        )
        self.assertEqual(duplicate_preview.json["will_import"], 0)
        self.assertEqual(duplicate_preview.json["duplicates"], 1)
        duplicate_result = destination.post("/api/notes/import", json=backup)
        self.assertEqual(duplicate_result.status_code, 200)
        self.assertEqual(duplicate_result.json["imported"], 0)
        self.assertEqual(duplicate_result.json["skipped"], 1)
        self.assertEqual(
            destination.get(
                f"/api/notes?view=archive"
            ).json["notes"][0]["title"],
            "Local edit",
        )
        with closing(sqlite3.connect(self.database_path)) as connection:
            owner_id = connection.execute(
                "SELECT browser_id FROM notes WHERE id = ?",
                (imported_note["id"],),
            ).fetchone()[0]
        destination_cookie = destination.get_cookie("quick_note_device")
        self.assertEqual(
            owner_id,
            hashlib.sha256(destination_cookie.value.encode("ascii")).hexdigest(),
        )

    def test_import_rejects_invalid_json_and_invalid_notes_without_partial_writes(self):
        destination = self.app.test_client()
        invalid_json = destination.post(
            "/api/notes/import",
            data="{broken",
            content_type="application/json",
        )
        self.assertEqual(invalid_json.status_code, 400)
        self.assertIn("valid JSON", invalid_json.json["error"])

        invalid_backup = {
            "format": "quick-note-backup",
            "version": 1,
            "notes": [
                {"id": 41, "title": "Valid", "content": "Would be first"},
                {
                    "id": 42,
                    "title": "Invalid",
                    "content": "Invalid category",
                    "category": "Unknown",
                },
            ],
        }
        response = destination.post("/api/notes/import", json=invalid_backup)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(destination.get("/api/notes").json["notes"], [])

    def test_import_accepts_empty_backup_and_keeps_private_password_protected(self):
        destination = self.app.test_client()
        empty_backup = {
            "format": "quick-note-backup",
            "version": 1,
            "notes": [],
        }
        preview = destination.post(
            "/api/notes/import/preview", json=empty_backup
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json["will_import"], 0)
        empty_import = destination.post("/api/notes/import", json=empty_backup)
        self.assertEqual(empty_import.status_code, 200)
        self.assertEqual(empty_import.json["imported"], 0)
        self.assertEqual(empty_import.json["skipped"], 0)

        password = "private import password"
        self.assertEqual(
            self.client.post(
                "/api/security/password",
                json={"password": password, "confirm_password": password},
            ).status_code,
            201,
        )
        self.client.post(
            "/api/private/notes",
            json={"title": "Private restore", "content": "Must remain protected"},
        )
        private_backup = self.client.get("/api/notes/export").json
        private_backup["security_settings"] = {
            "password_hash": "attempted overwrite",
            "password": "attempted password",
        }
        original_hash = database.get_security_password_hash(self.database_path)

        locked_import = destination.post(
            "/api/notes/import", json=private_backup
        )
        self.assertEqual(locked_import.status_code, 401)
        self.assertEqual(locked_import.json["code"], "private_notes_locked")
        self.assertEqual(destination.get("/api/private/notes").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/security/verify", json={"password": password}
            ).status_code,
            200,
        )
        self.assertEqual(
            destination.post(
                "/api/security/verify", json={"password": password}
            ).status_code,
            200,
        )
        restored = destination.post("/api/notes/import", json=private_backup)
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json["imported"], 1)
        self.assertEqual(destination.get("/api/notes").json["notes"], [])
        private_notes = destination.get("/api/private/notes").json["notes"]
        self.assertEqual(len(private_notes), 1)
        self.assertEqual(private_notes[0]["content"], "Must remain protected")
        self.assertEqual(
            database.get_security_password_hash(self.database_path), original_hash
        )

    def test_import_rolls_back_all_new_records_when_database_insert_fails(self):
        destination = self.app.test_client()
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.execute(
                """
                CREATE TRIGGER reject_imported_note
                BEFORE INSERT ON notes
                WHEN NEW.title = 'Reject this note'
                BEGIN
                    SELECT RAISE(ABORT, 'test import failure');
                END
                """
            )
            connection.commit()
        backup = {
            "format": "quick-note-backup",
            "version": 1,
            "notes": [
                {"id": 51, "title": "First note", "content": "Must roll back"},
                {
                    "id": 52,
                    "title": "Reject this note",
                    "content": "Trigger failure",
                },
            ],
        }
        response = destination.post("/api/notes/import", json=backup)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(destination.get("/api/notes").json["notes"], [])
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.execute("DROP TRIGGER reject_imported_note")
            connection.commit()

    def test_private_session_is_not_shared_between_clients(self):
        password = "shared private password"
        self.assertEqual(
            self.client.post(
                "/api/security/password",
                json={"password": password, "confirm_password": password},
            ).status_code,
            201,
        )
        private_note = self.client.post(
            "/api/private/notes",
            json={"title": "Private note", "content": "Password protected"},
        ).json["note"]
        second_client = self.app.test_client()
        second_client.get("/api/csrf-token")
        self.assertEqual(second_client.get("/api/private/notes").status_code, 401)
        self.assertEqual(
            second_client.post(
                "/api/security/verify", json={"password": password}
            ).status_code,
            200,
        )
        self.assertEqual(
            [note["id"] for note in second_client.get("/api/private/notes").json["notes"]],
            [],
        )
        self.assertEqual(
            second_client.put(
                f"/api/private/notes/{private_note['id']}",
                json={"title": "Cross-browser access", "content": "Denied"},
            ).status_code,
            404,
        )

    def test_notes_are_isolated_across_independent_sessions(self):
        note = self.create_note(title="Device A note", is_favorite=True).json["note"]
        other_device = self.app.test_client()
        self.assertEqual(other_device.get("/api/notes").json["notes"], [])
        updated = other_device.put(
            f"/api/notes/{note['id']}",
            json={"title": "Cross-device update", "content": "Must not work"},
        )
        self.assertEqual(updated.status_code, 404)
        self.assertEqual(
            self.client.get("/api/notes").json["notes"][0]["title"],
            "Device A note",
        )
        self.assertEqual(other_device.get("/api/notes?view=favorites").json["notes"], [])
        self.assertEqual(other_device.get("/api/notes?view=pinned").json["notes"], [])
        self.assertEqual(other_device.get("/api/notes?view=archive").json["notes"], [])
        self.assertEqual(other_device.get("/api/notes?view=trash").json["notes"], [])

        future = datetime.now() + timedelta(days=1)
        reminder_payload = {
            "note_id": note["id"],
            "reminder_description": "Device A reminder",
            "reminder_date": future.strftime("%Y-%m-%d"),
            "reminder_time": future.strftime("%H:%M"),
        }
        reminder = self.client.post("/api/reminders", json=reminder_payload).json["reminder"]
        self.assertEqual(other_device.get("/api/reminders").json["reminders"], [])
        self.assertEqual(
            other_device.patch(f"/api/reminders/{reminder['id']}/complete").status_code,
            404,
        )

    def test_create_search_filter_favorite_update_and_delete(self):
        created = self.create_note()
        self.assertEqual(created.status_code, 201)
        note_id = created.json["note"]["id"]

        self.assertEqual(len(self.client.get("/api/notes").json["notes"]), 1)
        self.assertEqual(
            len(self.client.get("/api/notes?search=quick&category=Ideas&priority=High").json["notes"]),
            1,
        )
        self.assertEqual(
            len(self.client.get("/api/notes?search=Project").json["notes"]), 1
        )
        self.assertEqual(
            len(self.client.get("/api/notes?search=application").json["notes"]), 1
        )
        self.assertEqual(
            len(
                self.client.get(
                    "/api/notes?search=idea&category=Ideas&priority=High"
                ).json["notes"]
            ),
            1,
        )
        self.assertEqual(len(self.client.get("/api/notes?category=Work").json["notes"]), 0)

        favorited = self.client.patch(
            f"/api/notes/{note_id}",
            data=json.dumps({"is_favorite": True}),
            content_type="application/json",
        )
        self.assertTrue(favorited.json["note"]["is_favorite"])
        self.assertEqual(len(self.client.get("/api/notes?favorite=true").json["notes"]), 1)

        updated = self.client.put(
            f"/api/notes/{note_id}",
            data=json.dumps(
                {
                    "title": "Updated idea",
                    "content": "Updated content",
                    "category": "Work",
                    "priority": "Medium",
                    "is_favorite": True,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(updated.json["note"]["title"], "Updated idea")
        self.assertEqual(
            len(self.client.get("/api/notes?search=Updated&category=Work").json["notes"]),
            1,
        )

        self.assertEqual(self.client.delete(f"/api/notes/{note_id}").status_code, 200)
        self.assertEqual(self.client.get("/api/notes").json["notes"], [])
        trashed = self.client.get("/api/notes?view=trash").json["notes"]
        self.assertEqual(len(trashed), 1)
        self.assertEqual(trashed[0]["id"], note_id)

        restored = self.client.patch(
            f"/api/notes/{note_id}", json={"is_deleted": False}
        )
        self.assertFalse(restored.json["note"]["is_deleted"])
        self.assertEqual(len(self.client.get("/api/notes").json["notes"]), 1)

        self.client.patch(f"/api/notes/{note_id}", json={"is_pinned": True})
        self.assertEqual(
            len(self.client.get("/api/notes?view=pinned").json["notes"]), 1
        )
        self.client.patch(f"/api/notes/{note_id}", json={"is_archived": True})
        self.assertEqual(self.client.get("/api/notes").json["notes"], [])
        self.assertEqual(
            len(self.client.get("/api/notes?view=archive").json["notes"]), 1
        )

    def test_archive_trash_restore_permanent_delete_and_clear_trash(self):
        archived_id = self.create_note(title="Archive me").json["note"]["id"]
        trashed_id = self.create_note(title="Restore me").json["note"]["id"]
        permanent_id = self.create_note(title="Delete forever").json["note"]["id"]
        clear_id = self.create_note(title="Clear with trash").json["note"]["id"]

        self.assertEqual(
            self.client.patch(
                f"/api/notes/{archived_id}", json={"is_archived": True}
            ).status_code,
            200,
        )
        self.assertEqual(
            [note["id"] for note in self.client.get("/api/notes").json["notes"]],
            [clear_id, permanent_id, trashed_id],
        )
        self.assertEqual(
            [note["id"] for note in self.client.get("/api/notes?view=archive").json["notes"]],
            [archived_id],
        )
        self.assertEqual(
            self.client.patch(
                f"/api/notes/{archived_id}", json={"is_archived": False}
            ).json["note"]["is_archived"],
            False,
        )

        self.assertEqual(
            self.client.delete(f"/api/notes/{trashed_id}").status_code, 200
        )
        self.assertEqual(
            [note["id"] for note in self.client.get("/api/notes?view=trash").json["notes"]],
            [trashed_id],
        )
        self.assertEqual(
            self.client.patch(
                f"/api/notes/{trashed_id}", json={"is_deleted": False}
            ).json["note"]["is_deleted"],
            False,
        )

        self.client.delete(f"/api/notes/{permanent_id}")
        permanently_deleted = self.client.delete(
            f"/api/notes/{permanent_id}/permanent"
        )
        self.assertEqual(permanently_deleted.status_code, 200)
        self.assertTrue(permanently_deleted.json["success"])
        self.assertEqual(
            self.client.delete(
                f"/api/notes/{permanent_id}/permanent"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/notes/{clear_id}/permanent"
            ).status_code,
            409,
        )

        self.client.delete(f"/api/notes/{trashed_id}")
        self.client.delete(f"/api/notes/{archived_id}")
        cleared = self.client.delete("/api/notes/trash")
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json["deleted"], 2)
        self.assertEqual(self.client.get("/api/notes?view=trash").json["notes"], [])
        self.assertEqual(
            self.client.get("/api/notes").json["notes"][0]["id"], clear_id
        )

    def test_private_trash_bulk_delete_requires_unlock(self):
        self.assertEqual(
            self.client.delete("/api/private/notes/trash").status_code, 401
        )
        self.client.post(
            "/api/security/password",
            json={
                "password": "secure private password",
                "confirm_password": "secure private password",
            },
        )
        private_note = self.client.post(
            "/api/private/notes",
            json={"title": "Private trash", "content": "Protected"},
        ).json["note"]
        self.client.delete(f"/api/private/notes/{private_note['id']}")

        stranger = self.app.test_client()
        self.assertEqual(
            stranger.delete(
                f"/api/notes/{private_note['id']}/permanent"
            ).status_code,
            404,
        )
        self.assertEqual(
            stranger.delete("/api/private/notes/trash").status_code, 401
        )
        self.assertEqual(
            self.client.get("/api/private/notes?view=trash").json["notes"][0]["id"],
            private_note["id"],
        )
        cleared = self.client.delete("/api/private/notes/trash")
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json["deleted"], 1)

    def test_rejects_invalid_note_and_unknown_filters(self):
        invalid_note = self.create_note(title="  ")
        self.assertEqual(invalid_note.status_code, 400)
        self.assertEqual(self.client.get("/api/notes?priority=Urgent").status_code, 400)

    def test_private_notes_require_password_and_are_excluded_from_public_apis(self):
        private_url = "/api/private/notes"
        self.assertEqual(self.client.get(private_url).status_code, 401)
        self.assertEqual(self.client.post(private_url, json={}).status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/security/password",
                json={"password": "short", "confirm_password": "short"},
            ).status_code,
            400,
        )

        password = "correct horse battery"
        mismatch = self.client.post(
            "/api/security/password",
            json={"password": password, "confirm_password": "different password"},
        )
        self.assertEqual(mismatch.status_code, 400)
        created_password = self.client.post(
            "/api/security/password",
            json={"password": password, "confirm_password": password},
        )
        self.assertEqual(created_password.status_code, 201)
        self.assertTrue(created_password.json["unlocked"])
        copied_private_cookie = self.client.get_cookie("quick_note_session")
        self.assertIsNotNone(copied_private_cookie)
        stored_hash = database.get_security_password_hash(self.database_path)
        self.assertIsNotNone(stored_hash)
        self.assertNotEqual(stored_hash, password)

        private_note = self.client.post(
            private_url,
            json={
                "title": "Private idea",
                "content": "Only visible when unlocked",
                "category": "Work",
                "priority": "High",
                "is_favorite": True,
                "is_pinned": False,
            },
        )
        self.assertEqual(private_note.status_code, 201)
        note_id = private_note.json["note"]["id"]
        self.assertTrue(private_note.json["note"]["is_private"])
        public_note = self.create_note(title="Public idea")
        self.assertEqual(public_note.status_code, 201)
        self.assertEqual(
            [note["title"] for note in self.client.get("/api/notes").json["notes"]],
            ["Public idea"],
        )

        stranger = self.app.test_client()
        self.assertEqual(
            stranger.put(
                f"/api/notes/{note_id}",
                json={
                    "title": "Leaked update",
                    "content": "Should not be accepted",
                },
            ).status_code,
            404,
        )
        updated = self.client.put(
            f"{private_url}/{note_id}",
            json={
                "title": "Updated private idea",
                "content": "Still private",
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["note"]["title"], "Updated private idea")
        self.assertEqual(updated.json["note"]["category"], "Work")
        self.assertEqual(updated.json["note"]["priority"], "High")
        self.assertTrue(updated.json["note"]["is_favorite"])
        self.assertFalse(updated.json["note"]["is_pinned"])

        self.client.post("/api/security/lock")
        self.assertEqual(self.client.get(private_url).status_code, 401)
        replay_client = self.app.test_client()
        replay_client.set_cookie("quick_note_session", copied_private_cookie.value)
        self.assertEqual(replay_client.get(private_url).status_code, 401)
        self.assertEqual(stranger.get(private_url).status_code, 401)
        self.assertEqual(
            stranger.patch(
                f"/api/notes/{note_id}/privacy", json={"is_private": False}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/security/verify", json={"password": "incorrect password"}
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/security/verify", json={"password": password}
            ).status_code,
            200,
        )
        refreshed = self.client.get(private_url)
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(refreshed.json["notes"][0]["title"], "Updated private idea")

        self.assertEqual(
            self.client.post(
                "/api/security/password/change",
                json={
                    "current_password": "incorrect password",
                    "new_password": "new secure password",
                    "confirm_password": "new secure password",
                },
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/security/password/change",
                json={
                    "current_password": password,
                    "new_password": "different secure password",
                    "confirm_password": "does not match",
                },
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/security/password/change",
                json={
                    "current_password": password,
                    "new_password": "new secure password",
                    "confirm_password": "new secure password",
                },
            ).status_code,
            200,
        )
        self.client.post("/api/security/lock")
        self.assertEqual(
            self.client.post(
                "/api/security/verify", json={"password": password}
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/security/verify", json={"password": "new secure password"}
            ).status_code,
            200,
        )

        made_public = self.client.patch(
            f"/api/notes/{note_id}/privacy", json={"is_private": False}
        )
        self.assertEqual(made_public.status_code, 200)
        self.assertFalse(made_public.json["note"]["is_private"])
        self.assertEqual(len(self.client.get("/api/notes").json["notes"]), 2)

    def test_private_notes_can_be_deleted_and_private_reminders_are_hidden(self):
        self.client.post(
            "/api/security/password",
            json={
                "password": "secure password",
                "confirm_password": "secure password",
            },
        )
        private_note = self.client.post(
            "/api/private/notes",
            json={"title": "Private reminder note", "content": "Private"},
        ).json["note"]
        public_note = self.create_note().json["note"]
        future = datetime.now() + timedelta(days=1)
        reminder_payload = {
            "note_id": public_note["id"],
            "reminder_description": "Public reminder",
            "reminder_date": future.strftime("%Y-%m-%d"),
            "reminder_time": future.strftime("%H:%M"),
        }
        self.assertEqual(self.client.post("/api/reminders", json=reminder_payload).status_code, 201)

        reminder_payload["note_id"] = private_note["id"]
        self.assertEqual(self.client.post("/api/reminders", json=reminder_payload).status_code, 400)
        self.assertEqual(len(self.client.get("/api/reminders").json["reminders"]), 1)

        self.client.post("/api/security/lock")
        self.assertEqual(
            self.client.delete(f"/api/private/notes/{private_note['id']}").status_code,
            401,
        )
        self.client.post("/api/security/verify", json={"password": "secure password"})
        self.assertEqual(
            self.client.delete(f"/api/private/notes/{private_note['id']}").status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/private/notes?view=trash").json["notes"][0]["id"],
            private_note["id"],
        )

    def test_private_session_expires_after_inactivity_and_refreshes_on_access(self):
        clock = [1_000.0]
        app = create_app(
            {
                "TESTING": True,
                "DATABASE": str(self.database_path),
                "PRIVATE_SESSION_CLOCK": lambda: clock[0],
            }
        )
        app.test_client_class = CsrfTestClient
        client = app.test_client()
        client.get("/api/csrf-token")
        password = "secure test password"
        setup = client.post(
            "/api/security/password",
            json={"password": password, "confirm_password": password},
        )
        self.assertEqual(setup.status_code, 201)
        private_url = "/api/private/notes"
        self.assertEqual(client.get(private_url).status_code, 200)

        clock[0] += 899
        active = client.get(private_url)
        self.assertEqual(active.status_code, 200)
        self.assertEqual(
            float(active.headers["X-Private-Session-Expires-In"]), 900.0
        )

        clock[0] += 901
        expired = client.get(private_url)
        self.assertEqual(expired.status_code, 401)

    def test_password_change_invalidates_other_unlocked_sessions(self):
        password = "original secure password"
        new_password = "replacement secure password"
        self.client.post(
            "/api/security/password",
            json={"password": password, "confirm_password": password},
        )
        other_client = self.app.test_client()
        self.assertEqual(
            other_client.post("/api/security/verify", json={"password": password}).status_code,
            200,
        )

        changed = self.client.post(
            "/api/security/password/change",
            json={
                "current_password": password,
                "new_password": new_password,
                "confirm_password": new_password,
            },
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(other_client.get("/api/private/notes").status_code, 401)
        self.assertEqual(self.client.get("/api/private/notes").status_code, 200)

    def test_reminder_crud_validation_filters_and_completion(self):
        note_id = self.create_note().json["note"]["id"]
        tomorrow = datetime.now() + timedelta(days=1)
        payload = {
            "note_id": note_id,
            "reminder_description": "Bring the project draft",
            "reminder_date": tomorrow.strftime("%Y-%m-%d"),
            "reminder_time": tomorrow.strftime("%H:%M"),
        }

        invalid = dict(payload, reminder_date="2000-01-01", reminder_time="09:00")
        self.assertEqual(
            self.client.post("/api/reminders", json=invalid).status_code, 400
        )

        created = self.client.post("/api/reminders", json=payload)
        self.assertEqual(created.status_code, 201)
        reminder_id = created.json["reminder"]["id"]
        self.assertEqual(created.json["reminder"]["note_title"], "Project idea")
        self.assertEqual(
            len(self.client.get("/api/reminders?status=Pending").json["reminders"]), 1
        )
        self.assertEqual(
            len(
                self.client.get(
                    f"/api/reminders?date={payload['reminder_date']}"
                ).json["reminders"]
            ),
            1,
        )

        updated_payload = dict(
            payload,
            reminder_description="Review the project draft",
            reminder_date=(tomorrow + timedelta(days=1)).strftime("%Y-%m-%d"),
        )
        updated = self.client.put(
            f"/api/reminders/{reminder_id}", json=updated_payload
        )
        self.assertEqual(
            updated.json["reminder"]["reminder_description"],
            "Review the project draft",
        )

        completed = self.client.patch(f"/api/reminders/{reminder_id}/complete")
        self.assertEqual(completed.json["reminder"]["status"], "Completed")
        self.assertEqual(
            len(self.client.get("/api/reminders?status=Completed").json["reminders"]),
            1,
        )
        self.assertEqual(
            self.client.delete(f"/api/reminders/{reminder_id}").status_code, 200
        )
        self.assertEqual(self.client.get("/api/reminders").json["reminders"], [])
        self.assertEqual(len(self.client.get("/api/notes").json["notes"]), 1)

    def test_due_reminder_is_claimed_only_once(self):
        note_id = self.create_note().json["note"]["id"]
        future = datetime.now() + timedelta(days=1)
        created = self.client.post(
            "/api/reminders",
            json={
                "note_id": note_id,
                "reminder_description": "A due notification",
                "reminder_date": future.strftime("%Y-%m-%d"),
                "reminder_time": future.strftime("%H:%M"),
            },
        )
        reminder_id = created.json["reminder"]["id"]
        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute(
                "UPDATE reminders SET reminder_date = '2000-01-01', "
                "reminder_time = '00:00' WHERE id = ?",
                (reminder_id,),
            )

        first_claim = self.client.get("/api/reminders/due")
        self.assertEqual(len(first_claim.json["reminders"]), 1)
        self.assertTrue(first_claim.json["reminders"][0]["notified"])
        self.assertEqual(
            self.client.get("/api/reminders/due").json["reminders"], []
        )

    def test_schema_upgrade_preserves_existing_notes(self):
        legacy_path = Path(self.temp_dir.name) / "legacy_notes.db"
        with closing(sqlite3.connect(legacy_path)) as connection, connection:
            connection.execute(
                """
                CREATE TABLE notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            connection.execute(
                "INSERT INTO notes "
                "(title, content, category, priority, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "Keep this note",
                    "Existing database data",
                    "Personal",
                    "Medium",
                    "2026-01-01T10:00:00+00:00",
                    "2026-01-01T10:00:00+00:00",
                ),
            )
            connection.execute(
                """
                CREATE TABLE reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            connection.execute(
                "INSERT INTO reminders "
                "(note_id, reminder_description, reminder_date, reminder_time, created_at) "
                "VALUES (1, ?, ?, ?, ?)",
                (
                    "Preserve this reminder",
                    "2026-01-02",
                    "10:00",
                    "2026-01-01T10:00:00+00:00",
                ),
            )
            connection.execute(
                """
                CREATE TABLE security_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    password_hash TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            legacy_password_hash = "scrypt:32768:8:1$legacy"
            connection.execute(
                "INSERT INTO security_settings (id, password_hash, updated_at) "
                "VALUES (1, ?, ?)",
                (legacy_password_hash, "2026-01-01T10:00:00+00:00"),
            )
            connection.execute(
                """
                CREATE TABLE private_sessions (
                    session_id TEXT PRIMARY KEY,
                    password_version TEXT NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO private_sessions "
                "(session_id, password_version, expires_at) VALUES (?, ?, ?)",
                ("legacy-private-session", "legacy-version", 2_000_000_000),
            )

        upgraded_app = create_app(
            {"TESTING": True, "DATABASE": str(legacy_path)}
        )
        upgraded_app.test_client_class = CsrfTestClient
        with upgraded_app.test_client() as client:
            client.get("/api/csrf-token")
            self.assertEqual(client.get("/api/notes").json["notes"], [])
            with closing(sqlite3.connect(legacy_path)) as connection:
                legacy_note = connection.execute(
                    "SELECT title, content, user_id, is_pinned, is_private "
                    "FROM notes WHERE id = 1"
                ).fetchone()
            self.assertEqual(legacy_note[0:2], ("Keep this note", "Existing database data"))
            self.assertIsNone(legacy_note[2])
            self.assertTrue(legacy_note[3])
            self.assertFalse(legacy_note[4])
            with closing(sqlite3.connect(legacy_path)) as connection:
                browser_owner = connection.execute(
                    "SELECT browser_id FROM notes WHERE id = 1"
                ).fetchone()[0]
            self.assertIsNone(browser_owner)
            with closing(sqlite3.connect(legacy_path)) as connection:
                legacy_reminder = connection.execute(
                    "SELECT reminder_description, note_id, user_id "
                    "FROM reminders WHERE id = 1"
                ).fetchone()
            self.assertEqual(
                legacy_reminder[0:2], ("Preserve this reminder", 1)
            )
            self.assertIsNone(legacy_reminder[2])
            with closing(sqlite3.connect(legacy_path)) as connection:
                legacy_private_session = connection.execute(
                    "SELECT session_id, user_id FROM private_sessions "
                    "WHERE session_id = 'legacy-private-session'"
                ).fetchone()
            self.assertEqual(legacy_private_session[0], "legacy-private-session")
            self.assertIsNone(legacy_private_session[1])
            self.assertEqual(
                database.get_security_password_hash(legacy_path),
                legacy_password_hash,
            )
            self.assertTrue(database.get_security_password_version(legacy_path))
            self.assertEqual(client.get("/api/reminders").json["reminders"], [])


if __name__ == "__main__":
    unittest.main()
