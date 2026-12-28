import { redirect } from "next/navigation";
import { auth, signOut } from "../auth";

export default async function Home() {
  const session = await auth();
  if (!session?.user) redirect("/sign-in");
  return <main className="shell">
    <p className="wordmark">Drammerly</p>
    <section className="entry" aria-labelledby="home-title">
      <p className="eyebrow">Your tasting notebook</p>
      <h1 id="home-title">Welcome, {session.user.name}.</h1>
      <p className="intro">You’re signed in. Your notebook is on its way.</p>
      <form action={async () => { "use server"; await signOut({ redirectTo: "/" }); }}>
        <button className="action-button" type="submit">Sign out</button>
      </form>
    </section>
  </main>;
}
