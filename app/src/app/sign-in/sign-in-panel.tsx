"use client";

import { signIn } from "next-auth/react";
import { useState } from "react";
import { SignInIllustration } from "./illustration";

const messages: Record<string, string> = {
  "not-invited": "This one’s invite-only. Ask Jeremy to add your Google email.",
  cancelled: "Sign-in didn’t finish. Try again when you’re ready.",
  "network-error": "Couldn’t connect to Google. Check your connection and try again.",
};

export function SignInPanel({ state }: { state?: string }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const message = failed ? messages["network-error"] : messages[state ?? ""];
  async function continueWithGoogle() {
    setBusy(true); setFailed(false);
    try { await signIn("google", { redirectTo: "/" }); }
    catch { setFailed(true); setBusy(false); }
  }
  return <main className="shell">
    <p className="wordmark">Drammerly</p>
    <section className="entry" aria-labelledby="welcome-title">
      <p className="eyebrow">A tasting notebook for friends</p>
      <h1 id="welcome-title">Good taste.<br />Better company.</h1>
      <p className="intro">Find your next whisky. Keep the ones you love. Remember what was in the glass.</p>
      <SignInIllustration />
      {message && <p role="alert" className="message">{message}</p>}
      <button type="button" className="google-button" onClick={continueWithGoogle} disabled={busy} aria-busy={busy}>
        {/* Existing design asset: standard-color Google mark, not recolored. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/google-g.png" alt="" width="20" height="20" />
        Continue with Google
      </button>
      {busy && <p role="status">Signing in… Returning from Google.</p>}
      {message && <a className="retry" href="/sign-in">{state === "not-invited" ? "Use a different account" : "Try again"}</a>}
      <p className="invitation">Invite only: Jeremy adds friends by their Google email.</p>
    </section>
  </main>;
}
