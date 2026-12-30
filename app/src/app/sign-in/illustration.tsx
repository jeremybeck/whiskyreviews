// Shared option A geometry and colour rule; illustrative aggregate counts only.
import { Fingerprint } from "../../components/flavour-profile";
import { guideSample } from "../../lib/fingerprint-guide";
export function SignInIllustration() {
  return <div className="fingerprint-sample sign-in-print">
    <Fingerprint data={guideSample} size={128} showDetails={false} />
    <p className="sign-in-print-caption">Lagavulin 16 · fingerprint from 104 sample tastings</p>
  </div>;
}
