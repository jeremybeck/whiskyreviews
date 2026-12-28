import type { ReactNode } from "react";
import { redirect } from "next/navigation";
import { auth } from "../../auth";
// Authenticate outside the streamed page loading boundary so signed-out requests
// get the existing sign-in redirect before any whisky/loading response is sent.
export default async function WhiskyLayout({ children }: { children: ReactNode }) {
  const session = await auth();
  if (!session?.user) redirect("/sign-in");
  return children;
}
