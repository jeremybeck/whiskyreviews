import { redirect, notFound } from "next/navigation";
import { auth } from "../../../auth";
import { getWhisky } from "../../../lib/whisky-runtime";
import { WhiskyState, WhiskyView } from "../../../components/whisky-view";
export default async function WhiskyPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ after?: string | string[] }> }) {
  const session = await auth();
  if (!session?.user) redirect("/sign-in");
  const { id } = await params, { after } = await searchParams;
  const cursor = typeof after === "string" ? after : "";
  const result = await getWhisky(id, cursor);
  if (result.state === "not_found") notFound();
  if (result.state !== "ready") return <WhiskyState kind={result.state} />;
  if (result.whisky.id !== id) redirect(`/whisky/${encodeURIComponent(result.whisky.id)}${cursor ? `?after=${encodeURIComponent(cursor)}` : ""}`);
  return <WhiskyView data={result.whisky} paged={!!cursor} />;
}
