import type {ReactNode} from 'react';
import type {FriendsData} from '../lib/friends';
import Link from "next/link";
import { catalogFrom } from "../lib/catalog-navigation";
import type {OwnTasting} from "../lib/tasting-contract";
import type { WhiskyData } from "../lib/whisky-data";
import { WhiskyExperience } from "./whisky-experience";
// Keep loading/not-found/error copy server-rendered outside the interactive boundary.
export function WhiskyView(props: { data:WhiskyData; comparison?:ReactNode;friends?:FriendsData|null;friendsUnavailable?:boolean; own?:OwnTasting|null;ownLabels?:Record<string,string>;ownUnavailable?:boolean;paged?:boolean; from?:string;pageCursor?:string }) { return <WhiskyExperience {...props} />; }
export function WhiskyState({ kind,from="/" }: { from?:string;kind: "not_loaded" | "error" | "loading" | "not_found" }) {
  const states = { not_loaded:["Catalog not loaded yet.","This bottle’s evidence will appear once the catalog is available."], error:["Couldn’t load this whisky.","The evidence is unavailable right now. Please try again."], loading:["Loading this whisky…","Reading its flavour evidence."], not_found:["Whisky not found.","This bottle isn’t in the collection yet."] };
  return <main className="shell"><nav className="whisky-nav" aria-label="Page"><Link href={catalogFrom(from)}>{catalogFrom(from).startsWith("/search?")?"← Back to results":"← Discover"}</Link><span className="wordmark">Drammerly</span></nav><section className="entry"><h1>{states[kind][0]}</h1><p role={kind==="error" ? "alert" : "status"}>{states[kind][1]}</p>{kind==="loading" && <div className="loading-print" aria-hidden="true" />}{kind==="error" && <a className="original-link" href="">Try again</a>}</section></main>;
}
