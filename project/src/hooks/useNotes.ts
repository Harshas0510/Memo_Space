import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase, type Note, type NoteDraft } from '@/lib/supabase';

export function useNotes() {
  const [notes, setNotes] = useState<Note[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    fetchNotes();
    return () => {
      mounted.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const fetchNotes = useCallback(async () => {
    setLoading(true);
    setError(null);
    const { data, error: err } = await supabase.from('notes').select('*');
    if (!mounted.current) return;
    if (err) {
      setError('Could not load your notes. Please check your connection and try again.');
      setNotes([]);
    } else {
      setNotes(Array.isArray(data) ? data : []);
    }
    setLoading(false);
  }, []);

  const createNote = useCallback(async (draft: NoteDraft): Promise<Note> => {
    const { data, error: err } = await supabase.from('notes').insert(draft).select().single();
    if (err || !data) throw new Error(err?.message ?? 'Failed to save the note.');
    setNotes((prev) => [data as Note, ...prev]);
    return data as Note;
  }, []);

  const updateNote = useCallback(async (id: string, draft: NoteDraft): Promise<Note> => {
    const { data, error: err } = await supabase
      .from('notes')
      .update({ ...draft, updated_at: new Date().toISOString() })
      .eq('id', id)
      .select()
      .single();
    if (err || !data) throw new Error(err?.message ?? 'Failed to update the note.');
    const updated = data as Note;
    setNotes((prev) => prev.map((n) => (n.id === id ? updated : n)));
    return updated;
  }, []);

  const toggleFavorite = useCallback(async (note: Note): Promise<void> => {
    const next = !note.is_favorite;
    setNotes((prev) => prev.map((n) => (n.id === note.id ? { ...n, is_favorite: next } : n)));
    const { error: err } = await supabase
      .from('notes')
      .update({ is_favorite: next, updated_at: new Date().toISOString() })
      .eq('id', note.id);
    if (err && mounted.current) {
      setNotes((prev) => prev.map((n) => (n.id === note.id ? { ...n, is_favorite: !next } : n)));
      throw new Error('Could not update favorite status.');
    }
  }, []);

  const deleteNote = useCallback(async (id: string): Promise<void> => {
    const { error: err } = await supabase.from('notes').delete().eq('id', id);
    if (err) throw new Error('Could not delete the note.');
    setNotes((prev) => prev.filter((n) => n.id !== id));
  }, []);

  return { notes, loading, error, fetchNotes, createNote, updateNote, toggleFavorite, deleteNote };
}
