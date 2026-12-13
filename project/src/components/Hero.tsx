import { Plus, Sparkles, CheckCircle2 } from 'lucide-react';

interface HeroProps {
  onCreate: () => void;
}

export default function Hero({ onCreate }: HeroProps) {
  return (
    <section className="relative overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-24 left-1/2 h-72 w-[42rem] -translate-x-1/2 rounded-full bg-gradient-to-r from-violet-300/50 via-blue-300/40 to-violet-300/50 blur-3xl dark:from-violet-700/30 dark:via-blue-700/25 dark:to-violet-700/30"
      />
      <div className="relative mx-auto max-w-3xl px-4 pb-14 pt-16 text-center sm:px-6 sm:pt-20">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-200 bg-white/70 px-3.5 py-1 text-xs font-medium text-violet-700 shadow-sm dark:border-violet-500/30 dark:bg-slate-800/70 dark:text-violet-300">
          <Sparkles className="h-3.5 w-3.5" />
          Your personal notes space
        </span>
        <h1 className="mt-5 text-4xl font-extrabold tracking-tight text-slate-900 dark:text-white sm:text-5xl">
          Welcome to{' '}
          <span className="bg-gradient-to-r from-violet-600 to-blue-500 bg-clip-text text-transparent dark:from-violet-400 dark:to-blue-400">
            MemoSpace!
          </span>
        </h1>
        <p className="mx-auto mt-4 max-w-xl text-base leading-relaxed text-slate-600 dark:text-slate-300 sm:text-lg">
          Capture your thoughts, organize your ideas, and never forget an important thing.
        </p>
        <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <button
            type="button"
            onClick={onCreate}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-blue-500 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-violet-500/30 transition-all hover:shadow-xl hover:shadow-violet-500/40 hover:brightness-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 focus-visible:ring-offset-2 active:scale-[0.98] dark:focus-visible:ring-offset-slate-900"
          >
            <Plus className="h-4 w-4" />
            Create New Note
          </button>
          <span className="inline-flex items-center gap-1.5 text-sm text-slate-500 dark:text-slate-400">
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            Saved instantly to the cloud
          </span>
        </div>
      </div>
    </section>
  );
}
