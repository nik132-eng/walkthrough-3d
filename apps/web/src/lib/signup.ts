/** Public sign-up is off unless env ALLOW_SIGNUP is 1/true/yes/on. Off: /signup and POST /api/signup say "ask your admin",
 *  and the sign-in and home pages show no sign-up link. Clients get their accounts (if any) from an admin in /admin. */
export const signupAllowed = () => /^(1|true|yes|on)$/i.test((process.env.ALLOW_SIGNUP ?? "").trim());

export const CLOSED_TEXT = "Accounts are made by the admin. If you were sent a walkthrough link, just open it; " +
  "if you need a sign-in, ask the person who sent you the link.";
