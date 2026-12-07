// Login page: a plain HTML form posted to /auth/login (works without JavaScript).
export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; next?: string }>;
}) {
  const { error, next } = await searchParams;
  return (
    <main className="min-h-screen flex items-center justify-center px-4">
      <form action="/auth/login" method="post" className="w-full max-w-sm bg-surface border border-line rounded-xl shadow-[var(--shadow-card)] p-8">
        <div className="w-10 h-10 rounded-lg bg-accent text-on-accent flex items-center justify-center font-semibold mb-4">∑</div>
        <h1 className="text-lg font-semibold">Analyse des quiz</h1>
        <p className="text-sm text-muted mt-1 mb-6">Accès réservé. Saisissez le mot de passe.</p>
        <input type="hidden" name="next" value={next ?? "/overview"} />
        <label className="block text-sm text-muted mb-1" htmlFor="password">
          Mot de passe
        </label>
        <input
          id="password"
          name="password"
          type="password"
          autoFocus
          required
          className="w-full border border-line rounded px-3 py-2 focus:outline-none focus:border-accent"
        />
        {error && <p className="text-sm text-bad mt-3">Mot de passe incorrect.</p>}
        <button className="mt-6 w-full bg-accent text-on-accent rounded-lg py-2 text-sm font-medium hover:opacity-90">
          Se connecter
        </button>
      </form>
    </main>
  );
}
