import { useEffect, useState } from 'react';
import { Loader2, Save, Star, X } from 'lucide-react';
import { CATEGORIES, PRIORITIES, type Note, type NoteDraft } from '@/lib/supabase';

export const EMPTY_DRAFT: NoteDraft = {
  title: '',
  content: '',
  category: 'Personal',
  priority: 'Medium',
  is_favorite: false,
};

interface NoteFormProps {
  open: boolean;
  editingNote: Note | null;
  onSave: (draft: NoteDraft) => Promise<void>;
  onClose: () => void;
}

export default function NoteForm({ open, editingNote, onSave, onClose }: NoteFormProps) {
  const [draft, setDraft] = useState<NoteDraft>(EMPTY_DRAFT);
  const [fieldErrors, setFieldErrors] = useState<{ title?: string; content?: string }>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setDraft(
      editingNote
        ? {
            title: editingNote.title,
            content: editingNote.content,
            category: editingNote.category,
            priority: editingNote.priority,
            is_favorite: editingNote.is_favorite,
          }
        : EMPTY_DRAFT,
    );
    setFieldErrors({});
  }, [open, editingNote]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const set = <K extends keyof NoteDraft>(key: K, value: NoteDraft[K]) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
    if (key === 'title' || key === 'content') {
      setFieldErrors((prev) => ({ ...prev, [key]: undefined }));
    }
  };

  const validate = (): boolean => {
    const errors: { title?: string; content?: string } = {};
    if (!draft.title.trim()) errors.title = 'Please enter a note title.';
    if (!draft.content.trim()) errors.content = 'Please write some content for your note.';
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!validate() || saving) return;
    setSaving(true);
    try {
      await onSave({
        title: draft.title.trim(),
        content: draft.content.trim(),
        category: draft.category,
        priority: draft.priority,
        is_favorite: draft.is_favorite,
      });
    } finally {
      setSaving(false);
    }
  };

  const inputClass = (hasError?: string) =>
    `w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:outline-none focus:ring-2 dark:bg-slate-900 dark:text-slate-100 dark:placeholder:text-slate-500 ${
      hasError
        ? 'border-red-400 focus:border-red-400 focus:ring-red-200 dark:border-red-500/60 dark:focus:ring-red-500/30'
        : 'border-slate-200 focus:border-violet-400 focus:ring-violet-200 dark:border-slate-600 dark:focus:border-violet-500 dark:focus:ring-violet-500/30'
    }`;

  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-slate-900/50 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="note-form-title"
      onClick={onClose}
    >
      <div
        className="dialog-enter max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-t-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-slate-700 dark:bg-slate-800 sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-5 flex items-center justify-between">
          <h2 id="note-form-title" className="text-lg font-semibold text-slate-900 dark:text-white">
            {editingNote ? 'Edit Note' : 'Create New Note'}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close note form"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:text-slate-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 dark:hover:text-slate-200"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div>
            <label htmlFor="note-title" className="mb-1.5 block text-sm font-medium text-slate-700 dark:text-slate-200">
              Title
            </label>
            <input
              id="note-title"
              type="text"
              value={draft.title}
              onChange={(e) => set('title', e.target.value)}
              placeholder="What is this note about?"
              className={inputClass(fieldErrors.title)}
              autoFocus
            />
            {fieldErrors.title && (
              <p className="mt-1.5 text-xs font-medium text-red-600 dark:text-red-400">{fieldErrors.title}</p>
            )}
          </div>

          <div>
            <label htmlFor="note-content" className="mb-1.5 block text-sm font-medium text-slate-700 dark:text-slate-200">
              Description / Content
            </label>
            <textarea
              id="note-content"
              value={draft.content}
              onChange={(e) => set('content', e.target.value)}
              placeholder="Write your note here..."
              rows={5}
              className={inputClass(fieldErrors.content)}
            />
            {fieldErrors.content && (
              <p className="mt-1.5 text-xs font-medium text-red-600 dark:text-red-400">{fieldErrors.content}</p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="note-category" className="mb-1.5 block text-sm font-medium text-slate-700 dark:text-slate-200">
                Category
              </label>
              <select
                id="note-category"
                value={draft.category}
                onChange={(e) => set('category', e.target.value)}
                className={inputClass()}
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="note-priority" className="mb-1.5 block text-sm font-medium text-slate-700 dark:text-slate-200">
                Priority
              </label>
              <select
                id="note-priority"
                value={draft.priority}
                onChange={(e) => set('priority', e.target.value)}
                className={inputClass()}
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <button
            type="button"
            onClick={() => set('is_favorite', !draft.is_favorite)}
            aria-pressed={draft.is_favorite}
            className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 ${
              draft.is_favorite
                ? 'border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-500/50 dark:bg-amber-500/10 dark:text-amber-300'
                : 'border-slate-200 text-slate-600 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-300 dark:hover:bg-slate-700'
            }`}
          >
            <Star className={`h-4 w-4 ${draft.is_favorite ? 'fill-amber-400 text-amber-400' : ''}`} />
            {draft.is_favorite ? 'Added to favorites' : 'Add to favorites'}
          </button>

          <div className="flex flex-col-reverse gap-3 border-t border-slate-100 pt-5 dark:border-slate-700/70 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={() => {
                setDraft(EMPTY_DRAFT);
                setFieldErrors({});
              }}
              className="rounded-xl border border-slate-200 px-5 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              Clear
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-5 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-blue-500 px-6 py-2.5 text-sm font-semibold text-white shadow-md shadow-violet-500/30 transition-all hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 dark:focus-visible:ring-offset-slate-800"
            >
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {saving ? 'Saving...' : editingNote ? 'Update Note' : 'Save Note'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
