import { redirect, notFound } from "next/navigation";
import { auth } from "../../../auth";
import { catalogFrom } from "../../../lib/catalog-navigation";
import { getWhisky } from "../../../lib/whisky-runtime";
import { WhiskyState, WhiskyView } from "../../../components/whisky-view";
import {getFriends} from '../../../lib/friends-runtime';
import {choiceLabel} from "../../../lib/tasting-contract";
import {getTastingContext,tastingMember} from "../../../lib/tasting-runtime";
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
  let own=null,ownUnavailable=false;let friends=null,friendsUnavailable=false;let ownLabels:Record<string,string>|undefined;
  try{const member=session.user.email?await tastingMember(session.user.email):null;const shared=member?await getFriends(member,result.whisky.id):null;if(shared?.ok)friends=shared.value;else friendsUnavailable=true;const context=member?await getTastingContext(member,result.whisky.id):null;if(context?.ok){own=context.value.own;if(own)ownLabels=Object.fromEntries(context.value.concepts.map(c=>[c.concept_id,choiceLabel(c)]));}else ownUnavailable=true;}catch{ownUnavailable=true;}
  return <WhiskyView friends={friends} friendsUnavailable={friendsUnavailable} ownLabels={ownLabels} own={own} ownUnavailable={ownUnavailable} data={result.whisky} paged={!!cursor} pageCursor={cursor} from={from} />;
}
