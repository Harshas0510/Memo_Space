export default function About() {
  return (
    <section className="mx-auto max-w-3xl px-4 py-16 sm:px-6">
      <h2 className="text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">About MemoSpace</h2>
      <p className="mt-4 leading-relaxed text-slate-600 dark:text-slate-300">
        MemoSpace is your personal notes space. Write a note, save it, and it is stored safely in the cloud —
        it will still be here after you close the browser or refresh the page.
      </p>
      <div className="mt-10 grid grid-cols-1 gap-5 sm:grid-cols-3">
        {[
          {
            title: 'Organize',
            body: 'Sort your notes into Personal, College, Work, Ideas, Reminders, and Others.',
          },
          {
            title: 'Prioritize',
            body: 'Mark notes Low, Medium, or High priority so the important ones stand out.',
          },
          {
            title: 'Find fast',
            body: 'Search by title or content, filter by category and priority, and sort by date.',
          },
        ].map((item) => (
          <div
            key={item.title}
            className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-800/70"
          >
            <h3 className="text-sm font-semibold text-violet-700 dark:text-violet-300">{item.title}</h3>
            <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-300">{item.body}</p>
          </div>
        ))}
      </div>
      <p className="mt-10 text-sm text-slate-500 dark:text-slate-400">
        Every note is saved to a live database through a secure connection the moment you press Save — no page
        reloads, no lost notes.
      </p>
    </section>
  );
}
