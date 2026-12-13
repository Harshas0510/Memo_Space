import { CalendarClock, Pencil, Star, Trash2 } from 'lucide-react';
import { formatDateTime } from '@/lib/supabase';
import type { Note } from '@/lib/supabase';

const CATEGORY_STYLES: Record<string, string> = {
  Personal: 'bg-pink-100 text-pink-700 dark:bg-pink-500/20 dark:text-pink-300',
  College: 'bg-sky-100 text-sky-700 dark:bg-sky-500/20 dark:text-sky-300',
  Work: 'bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-300',
  Ideas: 'bg-violet-100 text-violet-700 dark:bg-violet-500/20 dark:text-violet-300',
  Reminders: 'bg-teal-100 text-teal-700 dark:bg-teal-500/20 dark:text-teal-300',
  Others: 'bg-slate-100 text-slate-600 dark:bg-slate-500/20 dark:text-slate-300',
};

const PRIORITY_STYLES: Record<string, string> = {
  High: 'bg-red-100 text-red-700 ring-1 ring-red-200 dark:bg-red-500/15 dark:text-red-300 dark:ring-red-500/30',
  Medium:
    'bg-orange-100 text-orange-700 ring-1 ring-orange-200 dark:bg-orange-500/15 dark:text-orange-300 dark:ring-orange-500/30',
  Low: 'bg-emerald-100 text-emerald-700 ring-1 ring-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:ring-emerald-500/30',
};

function badgeStyle(map: Record<string, string>, key: string): string {
  return map[key] ?? map.Others;
}

interface NoteCardProps {
  note: Note;
  onEdit: (note: Note) => void;
  onDelete: (note: Note) => void;
  onToggleFavorite: (note: Note) => void;
}

export default function NoteCard({ note, onEdit, onDelete, onToggleFavorite }: NoteCardProps) {
  return (
    <article
      className={`group relative flex flex-col rounded-2xl border bg-white p-5 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lg dark:bg-slate-800/70 ${
        note.is_favorite
          ? 'border-amber-300/80 dark:border-amber-500/40'
          : 'border-slate-200 dark:border-slate-700'
      }`}
    >
      <div className="mb-2 flex items-start justify-between gap-3">
        <h3 className="text-base font-semibold leading-snug text-slate-900 dark:text-white">{note.title}</h3>
        <button
          type="button"
          onClick={() => onToggleFavorite(note)}
          aria-label={note.is_favorite ? 'Remove from favorites' : 'Add to favorites'}
          className={`shrink-0 rounded-lg p-1.5 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 ${
            note.is_favorite
              ? 'text-amber-400 hover:text-amber-500'
              : 'text-slate-300 hover:text-amber-400 dark:text-slate-600 dark:hover:text-amber-400'
          }`}
        >
          <Star className={`h-5 w-5 ${note.is_favorite ? 'fill-amber-400' : ''}`} />
        </button>
      </div>

      <p className="flex-1 whitespace-pre-wrap text-sm leading-relaxed text-slate-600 dark:text-slate-300">
        {note.content}
      </p>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${badgeStyle(CATEGORY_STYLES, note.category)}`}>
          {note.category}
        </span>
        <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${badgeStyle(PRIORITY_STYLES, note.priority)}`}>
          {note.priority}
        </span>
        {note.updated_at !== note.created_at && (
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-500 dark:bg-slate-700 dark:text-slate-400">
            Edited
          </span>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 dark:border-slate-700/70">
        <span className="inline-flex items-center gap-1.5 text-xs text-slate-400 dark:text-slate-500">
          <CalendarClock className="h-3.5 w-3.5" />
          {formatDateTime(note.created_at)}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => onEdit(note)}
            aria-label={`Edit note: ${note.title}`}
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 transition-colors hover:bg-violet-50 hover:text-violet-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 dark:text-slate-400 dark:hover:bg-violet-500/10 dark:hover:text-violet-300"
          >
            <Pencil className="h-3.5 w-3.5" />
            Edit
          </button>
          <button
            type="button"
            onClick={() => onDelete(note)}
            aria-label={`Delete note: ${note.title}`}
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-400 dark:text-slate-400 dark:hover:bg-red-500/10 dark:hover:text-red-400"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Delete
          </button>
        </div>
      </div>
    </article>
  );
}
