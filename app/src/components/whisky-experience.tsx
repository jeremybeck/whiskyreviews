"use client";
import { useState, type CSSProperties } from "react";
import Link from "next/link";
import { PHASES, originalPost, type Phase, type Family, dominantFamily, type WhiskyData } from "../lib/whisky-data";
import { Fingerprint, FamilyBreakdown, familyButtonId, type PrintSelection } from "./flavour-profile";
const number = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 2 });
export function WhiskyExperience({ data, paged = false }: { data: WhiskyData; paged?: boolean }) {
  const [phase,setPhase]=useState<Phase>("nose");
  const [open,setOpen]=useState<Family|null>(null);
  const [selection,setSelection]=useState<PrintSelection|null>(null);
  const select=(family:Family,nextPhase:Phase)=>{
    setPhase(nextPhase);setSelection({family,phase:nextPhase});
    const mentioned=data.phases[nextPhase].families[family]>0;setOpen(mentioned ? family : null);
    if(mentioned)requestAnimationFrame(()=>{const button=document.getElementById(familyButtonId(nextPhase,family));button?.scrollIntoView({behavior:"auto",block:"start"});button?.focus({preventScroll:true});});
  };
  const dominant = dominantFamily(data);
  const top = data.phases.nose.notes.filter((r) => r.level === "descriptor").slice(0,3);
  return <main className="whisky-shell" style={{ "--whisky-family":`var(--flavor-${dominant})` } as CSSProperties}>
    <nav className="whisky-nav" aria-label="Page"><Link href="/">← Home</Link><a className="fingerprint-guide-link" href={`/fingerprint-guide?from=${encodeURIComponent(`/whisky/${encodeURIComponent(data.id)}`)}`} onClick={event=>{
      // Capture the live pagination/anchor when activated, including same-page changes.
      event.currentTarget.href=`/fingerprint-guide?from=${encodeURIComponent(window.location.pathname+window.location.search+window.location.hash)}`;
    }}>How to read a fingerprint</a></nav>
    <div className="whisky-columns">
      <header className="whisky-hero">
        <p className="eyebrow whisky-facts">{data.facts.join(" · ") || "Expression profile"}</p>
        <h1>{data.name}</h1>
        <Fingerprint data={data} phase={phase} selection={selection} onSelect={select} />
        {!!top.length && <p className="top-descriptors">{top.map((r)=>r.label).join(" · ")}</p>}
        {data.phases.nose.total > 0 && <p className="hero-evidence"><span className="family-word">{dominant.charAt(0).toUpperCase()+dominant.slice(1)} on the nose:</span> <span className="number">{data.phases.nose.families[dominant]} of {data.phases.nose.total}</span> tastings mention it.</p>}
        <p className="subtle">{number(data.tastingCount)} Reddit tastings form this profile.</p>
        {data.tastingCount < 5 && <p className="early-read" role="status">Early read: {number(data.tastingCount)} {data.tastingCount===1 ? "tasting" : "tastings"}. A small evidence base.</p>}

      </header>
      <div className="whisky-detail">
        <section className="whisky-section" aria-labelledby="ratings-title"><h2 id="ratings-title">What people think</h2>
          {data.ratings.length ? <div className="rating-scales">{data.ratings.map((rating)=><div key={`${rating.scale_min}:${rating.scale_max}`} className="rating-summary"><p className="rating-number">{number(rating.mean)} <span>on {number(rating.scale_min)}–{number(rating.scale_max)}</span></p><p>{number(rating.n)} Reddit ratings · mean<br/>Median {number(rating.median)} on the same scale</p></div>)}</div> : <p className="subtle">No accepted ratings yet.</p>}
          {!!data.ratings.length && <p className="subtle">Each original rating scale stays separate.</p>}
        </section>
        <FamilyBreakdown data={data} phase={phase} open={open} onPhaseChange={p=>{setPhase(p);setOpen(null);setSelection(null);}} onOpenChange={f=>{setOpen(f);setSelection(f ? {family:f,phase} : null);}} />
        <section className="whisky-section" id="tastings" aria-labelledby="tastings-title"><h2 id="tastings-title">At the table</h2><p className="subtle">Reddit archive · up to 10 tastings per page{paged ? " · continued" : ""}</p>
          {!data.reviews.length && <p>No tastings on this page.</p>}
          {data.reviews.map(({doc,release}) => {
            const url = originalPost(doc.permalink);
            const releaseFacts = release ? [release.batch ? `Batch ${release.batch}` : null,release.vintage_year ? `Vintage ${release.vintage_year}` : null,release.bottling_year ? `Bottled ${release.bottling_year}` : null,release.abv !== null && release.abv !== undefined ? `${release.abv}% ABV` : null].filter(Boolean).join(" · ") : "";
            return <article className="tasting-row" key={doc.review_id}>
              <header><h3>{doc.reviewer ? `u/${doc.reviewer.replace(/^u\//,"")}` : "Reviewer unavailable"}</h3>{doc.rating ? <p className="number">{number(doc.rating.score)} on {number(doc.rating.scale_min)}–{number(doc.rating.scale_max)}</p> : <p className="subtle">No accepted rating</p>}</header>
              <span className="source-badge">Reddit</span>
              {releaseFacts && <p className="subtle">{releaseFacts}</p>}
              <ul className="tasting-picks">{PHASES.filter((p)=>doc.picks[p]?.length).map((p)=><li key={p}>{p}: {doc.picks[p].map((id)=>data.labels[id] ?? "Unlabelled note").join(", ")}</li>)}</ul>
              {doc.quote_excerpt && <blockquote>“{doc.quote_excerpt}”</blockquote>}
              {url && <a className="original-link" href={url} target="_blank" rel="noopener noreferrer">Open original post<span className="sr-only"> by {doc.reviewer ?? "unknown reviewer"} (new tab)</span></a>}
            </article>;
          })}
          <nav className="tasting-pagination" aria-label="Tasting pages">{paged && <Link href={`/whisky/${encodeURIComponent(data.id)}#tastings`}>First tastings</Link>}{data.hasMore && <Link href={`/whisky/${encodeURIComponent(data.id)}?after=${encodeURIComponent(data.nextCursor!)}#tastings`}>More tastings →</Link>}</nav>
        </section>
      </div>
    </div>
  </main>;
}
