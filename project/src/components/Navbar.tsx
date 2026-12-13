import { Moon, Sun } from 'lucide-react';

interface NavbarProps {
  activeView: 'home' | 'notes' | 'favorites' | 'about';
  dark: boolean;
  onToggleDark: () => void;
  onNavigate: (view: 'home' | 'notes' | 'favorites' | 'about') => void;
}

export default function Navbar({ activeView, dark, onToggleDark, onNavigate }: NavbarProps) {
  const links: Array<{ key: NavbarProps['activeView']; label: string }> = [
    { key: 'home', label: 'Home' },
    { key: 'notes', label: 'All Notes' },
    { key: 'favorites', label: 'Favorites' },
    { key: 'about', label: 'About' },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/70 dark:border-slate-700/60 bg-white/80 dark:bg-slate-900/80 backdrop-blur-md">
      <nav className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <button
          type="button"
          onClick={() => onNavigate('home')}
          className="flex items-center gap-2.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 rounded-xl"
        >
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-violet-500 to-blue-500 text-white shadow-md shadow-violet-300/50 dark:shadow-violet-900/40">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5" aria-hidden="true">
              <path d="M12 20h9" />
              <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4Z" />
            </svg>
          </span>
          <span className="text-lg font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Quick<span className="text-violet-600 dark:text-violet-400">Note</span>
          </span>
        </button>

        <ul className="hidden items-center gap-1 md:flex">
          {links.map((link) => (
            <li key={link.key}>
              <button
                type="button"
                onClick={() => onNavigate(link.key)}
                className={`rounded-lg px-3.5 py-2 text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 ${
                  activeView === link.key
                    ? 'bg-violet-100 text-violet-700 dark:bg-violet-500/20 dark:text-violet-300'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white'
                }`}
              >
                {link.label}
              </button>
            </li>
          ))}
        </ul>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onToggleDark}
            aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
            className="grid h-9 w-9 place-items-center rounded-lg border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700 dark:hover:text-white"
          >
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <select
            aria-label="Navigate"
            value={activeView}
            onChange={(e) => onNavigate(e.target.value as NavbarProps['activeView'])}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm text-slate-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 md:hidden"
          >
            {links.map((link) => (
              <option key={link.key} value={link.key}>
                {link.label}
              </option>
            ))}
          </select>
        </div>
      </nav>
    </header>
  );
}
