import type { AuthStore, Member } from "../../src/lib/store.ts";

// Local UI fixtures only. Production getStore explicitly rejects DRAMMERLY_E2E.
export const fixtureStore: AuthStore = {
  async allowed(email) { return email === "invited@example.test"; },
  async saveMember() {},
  async member(id) { return id === "google-fixture" ? { googleId: id, email: "invited@example.test", displayName: "Alex" } as Member : null; },
};
