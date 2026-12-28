import { redirect } from "next/navigation";
import { auth } from "../../auth";
import { SignInPanel } from "./sign-in-panel";

export default async function SignInPage({ searchParams }: { searchParams: Promise<{ state?: string }> }) {
  const session = await auth();
  if (session?.user) redirect("/");
  return <SignInPanel state={(await searchParams).state} />;
}
