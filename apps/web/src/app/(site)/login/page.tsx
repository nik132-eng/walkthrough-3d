import { safeNext } from "@/lib/auth";
import { signupAllowed } from "@/lib/signup";

export const dynamic = "force-dynamic";

export default async function Login({ searchParams }: { searchParams: Promise<{ next?: string; error?: string }> }) {
  const { next, error } = await searchParams;
  return (
    <>
      <h1>Sign in</h1>
      <form action="/api/login" method="post">
        <input type="hidden" name="next" value={safeNext(next)} />
        <label>Username<input name="username" autoComplete="username" required autoFocus /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button type="submit">Sign in</button>
      </form>
      {error === "1" && <p className="err" role="alert">Wrong username or password.</p>}
      {error === "2" && <p className="err" role="alert">Too many attempts. Wait 15 minutes and try again.</p>}
      {signupAllowed()
        ? <p>New here? <a href="/signup">Create an account</a></p>
        : <p className="muted" data-testid="no-signup">No account? Accounts are made by the admin; a walkthrough link you were sent opens without one.</p>}
    </>
  );
}
