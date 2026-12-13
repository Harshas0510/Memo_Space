import { useCallback, useEffect, useRef, useState } from 'react';
import Navbar from '@/components/Navbar';
import Hero from '@/components/Hero';
import NotesSection from '@/components/NotesSection';
import About from '@/components/About';
import NoteForm from '@/components/NoteForm';
import ConfirmDialog from '@/components/ConfirmDialog';
import ToastStack, { type Toast, type ToastKind } from '@/components/Toast';
import { useNotes } from '@/hooks/useNotes';
import { useDarkMode } from '@/hooks/useDarkMode';
import type { Note, NoteDraft } from '@/lib/supabase';

type View = 'home' | 'notes' | 'favorites' | 'about';

export default function App() {
  const { dark, toggleDark } = useDarkMode();
  const { notes, loading, error, fetchNotes, createNote, updateNote, toggleFavorite, deleteNote } = useNotes();

  const [view, setView] = useState<View>('home');
  const [formOpen, setFormOpen] = useState(false);
  const [editingNote, setEditingNote] = useState<Note | null>(null);
  const [noteToDelete, setNoteToDelete] = useState<Note | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toastId = useRef(0);

  const pushToast = useCallback((kind: ToastKind, message: string) => {
    const id = ++toastId.current;
    setToasts((prev) => [...prev, { id, kind, message }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  useEffect(() => {
    if (error) pushToast('error', error);
  }, [error, pushToast]);

  const openCreate = () => {
    setEditingNote(null);
    setFormOpen(true);
    document.getElementById('notes-section')?.scrollIntoView({ behavior: 'smooth' });
  };

  const openEdit = (note: Note) => {
    setEditingNote(note);
    setFormOpen(true);
  };

  const handleSave = async (draft: NoteDraft) => {
    try {
      if (editingNote) {
        await updateNote(editingNote.id, draft);
        pushToast('success', 'Note updated successfully.');
      } else {
        await createNote(draft);
        pushToast('success', 'Note saved successfully.');
      }
      setFormOpen(false);
      setEditingNote(null);
      setView('notes');
      window.setTimeout(() => {
        document.getElementById('notes-section')?.scrollIntoView({ behavior: 'smooth' });
      }, 50);
    } catch (err) {
      pushToast('error', err instanceof Error ? err.message : 'Something went wrong. Please try again.');
    }
  };

  const handleToggleFavorite = (note: Note) => {
    toggleFavorite(note).catch(() =>
      pushToast('error', 'Could not update favorite status. Please try again.'),
    );
  };

  const handleDelete = () => {
    if (!noteToDelete) return;
    const title = noteToDelete.title;
    deleteNote(noteToDelete.id)
      .then(() => pushToast('success', `Deleted "${title}".`))
      .catch(() => pushToast('error', 'Could not delete the note. Please try again.'))
      .finally(() => setNoteToDelete(null));
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-violet-50 via-blue-50/60 to-white text-slate-900 transition-colors dark:from-slate-950 dark:via-slate-900 dark:to-slate-950 dark:text-slate-100">
      <Navbar activeView={view} dark={dark} onToggleDark={toggleDark} onNavigate={setView} />

      <main>
        {view === 'home' && <Hero onCreate={openCreate} />}
        {view !== 'about' && (
          <NotesSection
            notes={notes}
            loading={loading}
            error={error}
            initialView={view === 'favorites' ? 'favorites' : 'notes'}
            onRefetch={fetchNotes}
            onEdit={openEdit}
            onDelete={setNoteToDelete}
            onToggleFavorite={handleToggleFavorite}
            onCreate={openCreate}
          />
        )}
        {view === 'about' && <About />}
      </main>

      <footer className="border-t border-slate-200/70 py-6 text-center text-xs text-slate-400 dark:border-slate-700/60 dark:text-slate-500">
        MemoSpace — Your Personal Notes Space
      </footer>

      <NoteForm
        open={formOpen}
        editingNote={editingNote}
        onSave={handleSave}
        onClose={() => {
          setFormOpen(false);
          setEditingNote(null);
        }}
      />

      <ConfirmDialog
        open={noteToDelete !== null}
        title="Delete this note?"
        description={
          noteToDelete
            ? `"${noteToDelete.title}" will be permanently deleted. This cannot be undone.`
            : ''
        }
        onConfirm={handleDelete}
        onCancel={() => setNoteToDelete(null)}
      />

      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
