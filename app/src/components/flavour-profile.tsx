"use client";
// Adapted from whisky design fingerprint.tsx/profile-bars.tsx at b8b14647bfe78a2f0b4beba3a9ebb30020b208b7.
import { useState, type CSSProperties } from "react";
import { FAMILIES, PHASES, dominantFamily, type Family, type WhiskyData } from "../lib/whisky-data";
export const titleCase = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const radii = { nose: [33, 47], palate: [19, 32], finish: [6, 18] } as const;
function cellPath(i: number, [inner, outer]: readonly [number, number]) {
  const tau = Math.PI * 2, start = i / 8 * tau - tau / 4 - tau / 16 + .035, end = (i + 1) / 8 * tau - tau / 4 - tau / 16 - .035;
  const point = (r: number, a: number) => `${(r * Math.cos(a)).toFixed(2)} ${(r * Math.sin(a)).toFixed(2)}`;
  return `M ${point(outer,start)} A ${outer} ${outer} 0 0 1 ${point(outer,end)} L ${point(inner,end)} A ${inner} ${inner} 0 0 0 ${point(inner,start)} Z`;
}
export function Fingerprint({ data }: { data: WhiskyData }) {
  return <figure className="whisky-print">
    <svg viewBox="-50 -50 100 100" width="216" height="216" role="img" aria-label={`Flavour fingerprint of ${data.name}. Nose outside, palate middle, finish inside. Counts below.`}>
      {PHASES.map((phase) => FAMILIES.map((family, i) => {
        const count = data.phases[phase].families[family], total = data.phases[phase].total;
        const rate = total ? count / total : 0;
        const strength = Math.min(1, rate / .75) ** .8;
        return <g key={`${phase}-${family}`} data-phase={phase} data-family={family} data-count={count} data-total={total}>
          <title>{`${titleCase(family)} · ${phase}: ${count} of ${total} tastings`}</title>
          <path d={cellPath(i,radii[phase])} fill="var(--muted)" />
          <path d={cellPath(i,radii[phase])} fill={`var(--flavor-${family})`} fillOpacity={strength < .12 ? 0 : strength} />
        </g>;
      }))}
      {data.tastingCount < 5 && <circle r="49" fill="none" stroke="var(--foreground)" strokeWidth=".6" strokeDasharray="2 2" />}
    </svg>
    <figcaption>Nose outside · palate middle · finish inside</figcaption>
    <ul className="print-key" aria-label="Fingerprint families">{FAMILIES.map((family) => <li key={family}><span aria-hidden="true" style={{ background:`var(--flavor-${family})` }} />{titleCase(family)}</li>)}</ul>
  </figure>;
}
export function FlavourProfile({ data }: { data: WhiskyData }) {
  const [phase, setPhase] = useState<typeof PHASES[number]>("nose");
  const [family, setFamily] = useState<Family>(dominantFamily(data));
  const evidence = data.phases[phase];
  const notes = evidence.notes.filter((row) => row.family === family && row.level !== "family");
  const bar = (label: string, count: number, key: string, level = "family") => <li key={key} className={`evidence-row evidence-${level}`} data-concept={key}>
    <div><span>{label}</span><span className="number">{count.toLocaleString("en-US")} of {evidence.total.toLocaleString("en-US")}</span></div>
    <span className="evidence-track" aria-hidden="true"><span style={{width:`${evidence.total ? count / evidence.total * 100 : 0}%`}} /></span>
  </li>;
  return <section aria-labelledby="inside-title" className="whisky-section">
    <h2 id="inside-title">Inside the glass</h2>
    <div className="family-chips" role="group" aria-label="Flavour families">{FAMILIES.map((f) => <button type="button" key={f} aria-pressed={family===f} onClick={() => setFamily(f)} style={{ "--family":`var(--flavor-${f})` } as CSSProperties}>{titleCase(f)}</button>)}</div>
    <div className="phase-tabs" role="group" aria-label="Profile phase">{PHASES.map((p) => <button type="button" key={p} aria-pressed={phase===p} onClick={() => setPhase(p)}>{titleCase(p)}</button>)}</div>
    <p className="evidence-base" data-testid="phase-base">{titleCase(phase)} · {evidence.total.toLocaleString("en-US")} tastings described this phase.</p>
    <ul className="evidence-bars">{bar(titleCase(family), evidence.families[family], family)}{notes.map((row) => bar(row.label, row.count, row.id, row.level))}</ul>
    {!notes.length && <p className="subtle">No detailed notes in this family for this phase.</p>}
    {evidence.notes.some((row)=>row.family===null) && <details><summary>Other observations · kept separate from the eight families</summary><ul className="evidence-bars">{evidence.notes.filter((row)=>row.family===null).map((row)=>bar(row.label,row.count,row.id,row.level))}</ul></details>}
    <p className="subtle">One tasting can mention more than one note. Counts aren’t pieces of a pie. Broader counts include their more specific notes.</p>
    <details><summary>All family counts, by phase</summary><div className="count-table"><table><caption>Each cell shows mentions / tastings that described that phase.</caption><thead><tr><th scope="col">Family</th>{PHASES.map((p)=><th scope="col" key={p}>{titleCase(p)}</th>)}</tr></thead><tbody>{FAMILIES.map((f)=><tr key={f}><th scope="row">{titleCase(f)}</th>{PHASES.map((p)=><td key={p}>{data.phases[p].families[f]} / {data.phases[p].total}</td>)}</tr>)}</tbody></table></div></details>
  </section>;
}
