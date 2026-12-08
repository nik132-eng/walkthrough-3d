import { CLOSED_TEXT, signupAllowed } from "@/lib/signup";

const ERRORS: Record<string, string> = {
  username: "Username: 3 to 40 of a-z 0-9 . _ -",
  password: "Password must be at least 10 characters.",
  email: "That email address does not look right.",
  taken: "That username is taken. Pick another.",
  rate: "Too many sign-ups from this network. Wait 15 minutes and try again.",
};

export const dynamic = "force-dynamic";

export default async function Signup({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  if (!signupAllowed()) {
    return (
      <>
        <h1>Ask your admin</h1>
        <p data-testid="signup-closed">{CLOSED_TEXT}</p>
        <p>Have an account? <a href="/login">Sign in</a></p>
      </>
    );
  }
  return (
    <>
      <h1>Create an account</h1>
      <p className="muted">Upload a floor plan, check the trace, and get a private 3D walkthrough link.</p>
      <form action="/api/signup" method="post">
        <label>Username<input name="username" autoComplete="username" required minLength={3} maxLength={40} pattern="[A-Za-z0-9._\-]{3,40}" autoFocus /></label>
        <label>Password (10+ characters)<input name="password" type="password" autoComplete="new-password" required minLength={10} /></label>
        <label>Email (optional)<input name="email" type="email" autoComplete="email" /></label>
        <button type="submit">Sign up</button>
      </form>
      {error && ERRORS[error] && <p className="err" role="alert">{ERRORS[error]}</p>}
      <p>Have an account? <a href="/login">Sign in</a></p>
    </>
  );
}
