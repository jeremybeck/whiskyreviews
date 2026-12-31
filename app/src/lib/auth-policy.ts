import type { NextAuthConfig } from "next-auth";
import { normalizeEmail, type AuthStore } from "./store.ts";
import {googleDisplayName} from './member-name.ts';

export function authCallbacks(store: () => Promise<AuthStore>): NonNullable<NextAuthConfig["callbacks"]> {
  return {
    async signIn({ account, profile }) {
      const email = normalizeEmail(profile?.email);
      if (account?.provider !== "google" || profile?.email_verified !== true || !email || typeof profile?.sub !== "string" || !profile.sub) return false;
      const db = await store();
      if (!await db.allowed(email)) return false;
      await db.saveMember({ googleId: profile.sub, email, displayName: googleDisplayName(profile.name) });
      return true;
    },
    async jwt({ token, account, profile }) {
      if (account) {
        if (account.provider !== "google" || profile?.email_verified !== true || typeof profile.sub !== "string" || !profile.sub) return null;
        token.sub = profile.sub;
        token.email = normalizeEmail(profile.email);
      }
      const email = normalizeEmail(token.email);
      if (!email || !token.sub) return null;
      const db = await store();
      // Do not trust stale JWT claims after an allowlist removal or account email change.
      if (!await db.allowed(email)) return null;
      const member = await db.member(token.sub);
      if (!member || member.email !== email) return null;
      token.name = member.displayName;
      return token;
    },
    async session({ session, token }) {
      session.user.name = token.name;
      session.user.email = token.email ?? "";
      return session;
    },
    async redirect({ baseUrl }) {
      // There is one post-login destination in this slice; ignore caller-supplied URLs.
      return new URL("/", baseUrl).href;
    },
  };
}
