import {COMPARISON_PHASE} from "../../../lib/bottle-comparison";
import {Suspense} from "react";
import {MatchCompare} from "../../../components/match-compare";
import {MemberComparison} from "../../../components/member-comparison";
import type {Concept} from "../../../lib/whisky-data";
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
  let member:string|null=null,concepts:Concept[]|null=null;let own=null,ownUnavailable=false;let friends=null,friendsUnavailable=false;let ownLabels:Record<string,string>|undefined;
  try{member=session.user.email?await tastingMember(session.user.email):null;const shared=member?await getFriends(member,result.whisky.id):null;if(shared?.ok)friends=shared.value;else friendsUnavailable=true;const context=member?await getTastingContext(member,result.whisky.id):null;if(context?.ok){concepts=context.value.concepts;own=context.value.own;if(own)ownLabels=Object.fromEntries(context.value.concepts.map(c=>[c.concept_id,choiceLabel(c)]));}else ownUnavailable=true;}catch{ownUnavailable=true;}
  const compareProps={bottle:result.whisky.phases[COMPARISON_PHASE],bottleName:result.whisky.name,id:result.whisky.id};
  const comparison=<Suspense fallback={<MatchCompare {...compareProps} state="loading"/>}><MemberComparison {...compareProps} member={member} concepts={concepts}/></Suspense>;
  return <WhiskyView comparison={comparison} friends={friends} friendsUnavailable={friendsUnavailable} ownLabels={ownLabels} own={own} ownUnavailable={ownUnavailable} data={result.whisky} paged={!!cursor} pageCursor={cursor} from={from} />;
}
