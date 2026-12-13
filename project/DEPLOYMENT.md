# Production deployment

## Vercel preparation status

The Flask entry point is `app.py` (`app` is a top-level Flask instance), and
`vercel.json` selects Vercel's Flask framework preset. Python is pinned to 3.12,
and the Flask templates and public assets are included in the function bundle.
Assets are under `public/static/`, where Vercel serves them from its CDN; local
Flask continues to serve the same `/static/...` paths.

**This project is not ready for a Vercel deployment yet.** The current
`database.py` uses SQLite directly, and Vercel's function filesystem is not a
persistent database. Setting `QUICK_NOTE_DATABASE` to a file path or setting a
`DATABASE_URL` does not make this code use PostgreSQL. Do not deploy this
version with real notes until PostgreSQL support and the SQLite-to-PostgreSQL
data migration have been implemented and verified.

The repository also contains a separate Vite/React/Supabase scaffold. Flask is
the application currently served by `app.py`; the existing Supabase migration
is not a compatible replacement schema for it and grants anonymous shared-note
access. Do not apply that migration for the Flask deployment: it does not
preserve the Flask app's browser ownership, reminders, or private-note model.

Before that migration, make a SQLite online backup and freeze writes. Migrate
the notes, reminders, ownership IDs, private-note settings, and import
deduplication records in a transaction; preserve IDs and timestamps; then
compare source and destination row counts and verify representative notes,
reminders, archive/trash states, and private-note access in staging. Keep the
original SQLite backup read-only until those checks pass. The local database
was inspected during preparation and currently contains zero notes, reminders,
users, private-note settings, and import records.

After PostgreSQL support is added, configure these Vercel environment
variables for Production, Preview, and Development as appropriate:

```text
APP_ENV=production
FLASK_SECRET_KEY=<long random secret>
SESSION_COOKIE_SECURE=true
DATABASE_URL=<managed PostgreSQL pooled connection URI>
```

`DATABASE_URL` is a future requirement; the current SQLite code does not read
it. Use a managed PostgreSQL provider and its serverless/pooler connection URI.
The deployment is not complete until a staging build, persistent-write test,
restart/read-back test, and migration verification succeed. No deployment has
been performed.

The application is configured for a single Linux host running Waitress behind
Caddy. Caddy terminates HTTPS; the SQLite database must live on persistent
storage. The Flask development server is only for local development.

This app has no user accounts. Notes and reminders are separated by a random,
HttpOnly browser cookie, so each browser profile has its own server-side data.
The server stores only a SHA-256 digest of the cookie and never accepts a
browser ID from note API payloads. The cookie is a bearer identifier: people
using the same browser profile share its notes, and anyone who copies that
cookie can act as that browser. HTTPS is required in production. Notes do not
sync between different browsers/devices.

1. Point a DNS `A`/`AAAA` record for your domain at the host and install Caddy.
2. Install the project requirements in a virtual environment and create a
   persistent, service-owned directory for the database, for example
   `/var/lib/quick-note`.
3. Configure the service environment (keep the secret out of source control):

   ```sh
   APP_ENV=production
   FLASK_SECRET_KEY=<a-long-random-secret>
   SESSION_COOKIE_SECURE=true
   QUICK_NOTE_DATABASE=/var/lib/quick-note/quick_notes.db
   ```

   Generate a secret with
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. Run the WSGI application with Waitress, bound to loopback:

   ```sh
   waitress-serve --listen=127.0.0.1:8000 --threads=8 wsgi:app
   ```

   Run this command under a process manager such as systemd. Do not expose port
   8000 directly to the internet.
5. Configure Caddy with your real domain:

   ```caddy
   notes.example.com {
       reverse_proxy 127.0.0.1:8000
   }
   ```

   Caddy obtains and renews TLS certificates automatically when DNS and
   firewall access are correct. Verify the public HTTPS URL and certificate
   before sharing it. Production startup intentionally fails unless the
   persistent secret and secure-cookie setting are configured.
6. Back up the SQLite database regularly using SQLite's online backup API,
   keep backups outside the database directory, and test restoring them. Keep
   a single application host for SQLite; multi-host deployments require a
   shared server database instead.

There is no registration, login, or logout. The additive SQLite migration adds
a `browser_id` column to notes, reminders, and private-note unlock sessions;
existing `user_id` columns and account tables are retained. Legacy records with
no browser ID remain intact but hidden rather than being assigned to whichever
browser visits first. Before mapping any such records, back up the database,
identify the originating browser for each note and its reminders, and update
only those selected rows to that browser's server-derived ID. Verify row counts
and test restoring the backup. A browser that loses its cookie cannot recover
its notes automatically, but the records remain in SQLite for an explicit
recovery.

While a page is visible, the browser refreshes its current view from the server
every 15 seconds; edits are saved to SQLite through the API immediately.

Use **Export Notes** in the sidebar to download the current browser's notes as
`quick_notes_backup.json`. The export includes note statuses and reminder
details. If that browser has private notes, unlock them with the existing
private-note password before downloading the complete backup; an empty backup
is valid and contains an empty `notes` array.

Use **Import Notes** to validate a MemoSpace JSON backup and preview the number
of new notes, duplicate notes, reminders, and private notes before confirming.
Imports only add records; repeats of the same backup note ID are skipped.
Private notes require the current browser's private-note session to be unlocked.
