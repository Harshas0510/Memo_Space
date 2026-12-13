/*
# Create notes table for Quick Note app (single-tenant, no auth)

1. New Tables
- `notes`
  - `id` (uuid, primary key, default gen_random_uuid())
  - `title` (text, not null) — note title
  - `content` (text, not null) — note description / body
  - `category` (text, not null, default 'Others') — Personal, College, Work, Ideas, Reminders, Others
  - `priority` (text, not null, default 'Medium') — Low, Medium, High
  - `is_favorite` (boolean, not null, default false) — favorite status
  - `created_at` (timestamptz, default now())
  - `updated_at` (timestamptz, default now())

2. Security
- Enable RLS on `notes`.
- Grant SELECT, INSERT, UPDATE, DELETE to `anon` + `authenticated` (no sign-in in this app; data is intentionally shared/single-tenant).
- Policies allow anon + authenticated full CRUD on the shared notes.

3. Notes
- Single-tenant app with no sign-in screen, so `USING (true)` / `WITH CHECK (true)` policies are intentional here.
- Index on `created_at` to support newest/oldest sorting.
*/

CREATE TABLE IF NOT EXISTS notes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  title text NOT NULL,
  content text NOT NULL,
  category text NOT NULL DEFAULT 'Others',
  priority text NOT NULL DEFAULT 'Medium',
  is_favorite boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS notes_created_at_idx ON notes (created_at DESC);

ALTER TABLE notes ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE, DELETE ON notes TO anon, authenticated;

DROP POLICY IF EXISTS "Anyone can read notes" ON notes;
CREATE POLICY "Anyone can read notes" ON notes
FOR SELECT
TO anon, authenticated
USING (true);

DROP POLICY IF EXISTS "Anyone can create notes" ON notes;
CREATE POLICY "Anyone can create notes" ON notes
FOR INSERT
TO anon, authenticated
WITH CHECK (true);

DROP POLICY IF EXISTS "Anyone can update notes" ON notes;
CREATE POLICY "Anyone can update notes" ON notes
FOR UPDATE
TO anon, authenticated
USING (true)
WITH CHECK (true);

DROP POLICY IF EXISTS "Anyone can delete notes" ON notes;
CREATE POLICY "Anyone can delete notes" ON notes
FOR DELETE
TO anon, authenticated
USING (true);
