import NextAuth from "next-auth";
import Google from "next-auth/providers/google";
import { authCallbacks } from "./lib/auth-policy.ts";
import { getStore } from "./lib/store.ts";

export const { auth, handlers, signIn, signOut } = NextAuth({
  providers: [Google],
  session: { strategy: "jwt", maxAge: 60 * 60 * 24 * 7 },
  useSecureCookies: process.env.NODE_ENV === "production",
  pages: { signIn: "/sign-in", error: "/auth-error" },
  callbacks: authCallbacks(getStore),
  // Never log an OAuth profile, token, email or provider error details.
  logger: { error() { console.error("Authentication request failed"); }, warn() {}, debug() {} },
});
