import Link from 'next/link';
import { Fingerprint } from './flavour-profile';
import type { Recommendation } from '../lib/whisky-similarity';
export function SimilarWhiskies({rows=[]}:{rows?:Recommendation[]}) {
  if(rows.length<2)return null;
  return <section className="whisky-section similar-whiskies" aria-labelledby="similar-whiskies-title">
    <h2 id="similar-whiskies-title">Whiskeys like this one</h2>
    <ul className="catalog-rows">{rows.slice(0,5).map(row=><li key={row.id}>
      <Link className="catalog-row" href={`/whisky/${encodeURIComponent(row.id)}`}>
        <span className="catalog-mini" aria-hidden="true"><Fingerprint data={row} size={48} names={false} showDetails={false}/></span>
        <span className="similar-whisky-copy"><span className="catalog-row-name">{row.name}</span>
          <span className="catalog-row-meta">{[...row.meta,`${row.tastingCount.toLocaleString('en-US')} tastings`].join(' · ')}</span>
          <span className="similar-whisky-reason">{row.reason}</span>
        </span>
      </Link>
    </li>)}</ul>
  </section>;
}
