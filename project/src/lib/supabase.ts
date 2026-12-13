import { createClient } from '@supabase/supabase-js';

export const CATEGORIES = ['Personal', 'College', 'Work', 'Ideas', 'Reminders', 'Others'] as const;
export type Category = (typeof CATEGORIES)[number];

export const PRIORITIES = ['Low', 'Medium', 'High'] as const;
export type Priority = (typeof PRIORITIES)[number];

export interface Note {
  id: string;
  title: string;
  content: string;
  category: string;
  priority: string;
  is_favorite: boolean;
  created_at: string;
  updated_at: string;
}

export type NoteDraft = Pick<Note, 'title' | 'content' | 'category' | 'priority'> & {
  is_favorite: boolean;
};

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL;
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY;

export const supabase = createClient(supabaseUrl, supabaseAnonKey);

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}
