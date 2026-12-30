import { redirect, notFound } from "next/navigation";
import { auth } from "../../../auth";
import { catalogFrom } from "../../../lib/catalog-navigation";
import { getWhisky } from "../../../lib/whisky-runtime";
import { WhiskyState, WhiskyView } from "../../../components/whisky-view";
export default async function WhiskyPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ after?: string | string[];from?:string|string[] }> }) {
  const session = await auth();
  if (!session?.user) redirect("/sign-in");
  const { id } = await params, { after,from:rawFrom } = await searchParams;
  const cursor = typeof after === "string" ? after : "";
  const from=catalogFrom(rawFrom);
  const result = await getWhisky(id, cursor);
  if (result.state === "not_found") notFound();
  if (result.state !== "ready") return <WhiskyState kind={result.state} from={from} />;
  if (result.whisky.id !== id){const query=new URLSearchParams();if(cursor)query.set('after',cursor);if(rawFrom)query.set('from',from);redirect(`/whisky/${encodeURIComponent(result.whisky.id)}${query.size?'?'+query:''}`);}
  return <WhiskyView data={result.whisky} paged={!!cursor} pageCursor={cursor} from={from} />;
}
