import { useMemo, useState } from 'react';
import { ArrowDownWideNarrow, ArrowUpNarrowWide, RefreshCw, Search, SlidersHorizontal, Star, WifiOff } from 'lucide-react';
import NoteCard from '@/components/NoteCard';
import { CATEGORIES, PRIORITIES, type Note } from '@/lib/supabase';

type SortOrder = 'newest' | 'oldest';

interface NotesSectionProps {
  notes: Note[];
  loading: boolean;
  error: string | null;
  initialView: 'notes' | 'favorites';
  onRefetch: () => void;
  onEdit: (note: Note) => void;
  onDelete: (note: Note) => void;
  onToggleFavorite: (note: Note) => void;
  onCreate: () => void;
}

export default function NotesSection({
  notes,
  loading,
  error,
  initialView,
  onRefetch,
  onEdit,
  onDelete,
  onToggleFavorite,
  onCreate,
}: NotesSectionProps) {
  const [view, setView] = useState<'all' | 'favorites'>(initialView === 'favorites' ? 'favorites' : 'all');
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('All');
  const [priority, setPriority] = useState('All');
  const [sort, setSort] = useState<SortOrder>('newest');

  const stats = useMemo(
    () => ({
      total: notes.length,
      favorites: notes.filter((n) => n.is_favorite).length,
    }),
    [notes],
  );

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = notes.filter((note) => {
      if (view === 'favorites' && !note.is_favorite) return false;
      if (category !== 'All' && note.category !== category) return false;
      if (priority !== 'All' && note.priority !== priority) return false;
      if (q && !note.title.toLowerCase().includes(q) && !note.content.toLowerCase().includes(q)) return false;
      return true;
    });
    filtered.sort((a, b) =>
      sort === 'newest'
        ? b.created_at.localeCompare(a.created_at)
        : a.created_at.localeCompare(b.created_at),
    );
    return filtered;
  }, [notes, view, search, category, priority, sort]);

  const hasActiveFilters = view === 'favorites' || search.trim() !== '' || category !== 'All' || priority !== 'All';

  return (
    <section id="notes-section" className="mx-auto max-w-6xl px-4 pb-20 sm:px-6">
      <div className="grid grid-cols-2 gap-4 sm:max-w-sm">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-800/70">
          <p className="text-2xl font-bold text-slate-900 dark:text-white">{stats.total}</p>
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">Total notes</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-800/70">
          <p className="inline-flex items-center gap-1.5 text-2xl font-bold text-amber-500">
            {stats.favorites}
            <Star className="h-5 w-5 fill-amber-400 text-amber-400" />
          </p>
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">Favorites</p>
        </div>
      </div>

      <div className="mt-8 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800" role="tablist" aria-label="Note views">
          {(['all', 'favorites'] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 ${
                view === v
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white'
                  : 'text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              {v === 'favorites' && <Star className={`h-3.5 w-3.5 ${view === v ? 'fill-amber-400 text-amber-400' : ''}`} />}
              {v === 'all' ? 'All Notes' : 'Favorites'}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 lg:flex lg:items-center">
          <div className="relative sm:col-span-2 lg:w-56">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search notes..."
              aria-label="Search notes by title and content"
              className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-violet-400 focus:outline-none focus:ring-2 focus:ring-violet-200 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100 dark:focus:border-violet-500 dark:focus:ring-violet-500/30"
            />
          </div>

          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            aria-label="Filter by category"
            className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 focus:border-violet-400 focus:outline-none focus:ring-2 focus:ring-violet-200 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:focus:border-violet-500 dark:focus:ring-violet-500/30"
          >
            <option value="All">All categories</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            aria-label="Filter by priority"
            className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 focus:border-violet-400 focus:outline-none focus:ring-2 focus:ring-violet-200 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:focus:border-violet-500 dark:focus:ring-violet-500/30"
          >
            <option value="All">All priorities</option>
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => setSort((s) => (s === 'newest' ? 'oldest' : 'newest'))}
            aria-label={`Currently sorting by ${sort === 'newest' ? 'newest first. Activate to sort by oldest first' : 'oldest first. Activate to sort by newest first'}`}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            {sort === 'newest' ? (
              <ArrowDownWideNarrow className="h-4 w-4 text-violet-500" />
            ) : (
              <ArrowUpNarrowWide className="h-4 w-4 text-violet-500" />
            )}
            {sort === 'newest' ? 'Newest' : 'Oldest'}
          </button>
        </div>
      </div>

      <div className="mt-8">
        {loading ? (
          <div className="grid place-items-center gap-3 py-20 text-center">
            <RefreshCw className="h-8 w-8 animate-spin text-violet-500" />
            <p className="text-sm font-medium text-slate-500 dark:text-slate-400">Loading your notes...</p>
          </div>
        ) : error ? (
          <div className="grid place-items-center gap-3 rounded-2xl border border-red-200 bg-red-50 py-16 text-center dark:border-red-500/40 dark:bg-red-950/40">
            <WifiOff className="h-8 w-8 text-red-500" />
            <p className="max-w-sm text-sm font-medium text-red-700 dark:text-red-300">{error}</p>
            <button
              type="button"
              onClick={onRefetch}
              className="inline-flex items-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-red-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400"
            >
              <RefreshCw className="h-4 w-4" />
              Try again
            </button>
          </div>
        ) : visible.length === 0 ? (
          <div className="grid place-items-center gap-3 rounded-2xl border border-dashed border-slate-300 bg-white/60 py-16 text-center dark:border-slate-600 dark:bg-slate-800/40">
            <span className="grid h-12 w-12 place-items-center rounded-full bg-violet-100 text-violet-600 dark:bg-violet-500/15 dark:text-violet-300">
              <SlidersHorizontal className="h-5 w-5" />
            </span>
            {notes.length === 0 ? (
              <>
                <p className="text-base font-semibold text-slate-800 dark:text-slate-100">No notes yet</p>
                <p className="max-w-xs text-sm text-slate-500 dark:text-slate-400">
                  Your space is empty. Create your first note and it will be saved here safely.
                </p>
                <button
                  type="button"
                  onClick={onCreate}
                  className="mt-1 rounded-xl bg-gradient-to-r from-violet-600 to-blue-500 px-5 py-2.5 text-sm font-semibold text-white shadow-md shadow-violet-500/30 transition-all hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400"
                >
                  Create New Note
                </button>
              </>
            ) : hasActiveFilters ? (
              <>
                <p className="text-base font-semibold text-slate-800 dark:text-slate-100">No matching notes</p>
                <p className="max-w-xs text-sm text-slate-500 dark:text-slate-400">
                  {view === 'favorites'
                    ? 'You have no favorites here yet. Tap the star on a note to add one.'
                    : 'Try a different search term or clear the filters.'}
                </p>
                {view === 'all' && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearch('');
                      setCategory('All');
                      setPriority('All');
                    }}
                    className="mt-1 rounded-xl border border-slate-200 px-5 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-700"
                  >
                    Clear filters
                  </button>
                )}
              </>
            ) : null}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {visible.map((note) => (
              <NoteCard
                key={note.id}
                note={note}
                onEdit={onEdit}
                onDelete={onDelete}
                onToggleFavorite={onToggleFavorite}
              />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
