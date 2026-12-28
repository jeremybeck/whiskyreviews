// Static sign-in artwork adapted from the approved design's Fingerprint/coastal
// fixture. Illustrative sample only; not imported catalog data or a live count.
const families = ["fruity", "floral", "peaty", "cereal", "woody", "feinty", "spicy", "sulphury"];
const sample = [[.24,.04,.82,.08,.34,.12,.26,.03], [.38,.03,.76,.12,.3,.1,.34,.02], [.12,.01,.7,.06,.36,.14,.22,.02]];
const radii = [[33,47],[19,32],[6,18]];
function cell(index: number, inner: number, outer: number) {
  const start = index / 8 * Math.PI * 2 - Math.PI / 2 - Math.PI / 8 + .035;
  const end = (index + 1) / 8 * Math.PI * 2 - Math.PI / 2 - Math.PI / 8 - .035;
  const point = (r: number, angle: number) => `${(r*Math.cos(angle)).toFixed(2)} ${(r*Math.sin(angle)).toFixed(2)}`;
  return `M ${point(outer,start)} A ${outer} ${outer} 0 0 1 ${point(outer,end)} L ${point(inner,end)} A ${inner} ${inner} 0 0 0 ${point(inner,start)} Z`;
}
export function SignInIllustration() {
  return <figure className="fingerprint-sample">
    <svg viewBox="-50 -50 100 100" width="160" height="160" aria-hidden="true">
      {radii.flatMap(([inner,outer], phase) => families.map((family, index) => {
        const strength = Math.min(1, (Math.round(sample[phase][index]*104)/104)/.75) ** .8;
        return <g key={`${phase}-${family}`}>
          <path d={cell(index,inner,outer)} fill="var(--muted)" />
          <path d={cell(index,inner,outer)} fill={`var(--flavor-${family})`} fillOpacity={strength < .12 ? 0 : strength} />
        </g>;
      }))}
    </svg>
    <figcaption>Lagavulin 16 · fingerprint from 104 sample tastings</figcaption>
  </figure>;
}
