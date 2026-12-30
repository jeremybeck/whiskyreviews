/** Accepted archive aggregates with explicitly known scale bounds; no inferred scale. */
export interface RatingAggregate { scale_min:number; scale_max:number; mean:number; n:number }
export interface PooledRating { value:number; n:number }
type Fraction={numerator:bigint;denominator:bigint};
const ZERO=BigInt(0),ONE=BigInt(1),TEN=BigInt(10);
function fraction(numerator:bigint,denominator:bigint):Fraction {
  let a=numerator<ZERO?-numerator:numerator,b=denominator;
  while(b!==ZERO){const rest=a%b;a=b;b=rest;}
  return {numerator:numerator/(a||ONE),denominator:denominator/(a||ONE)};
}
// Treat each supplied decimal as written, avoiding binary arithmetic at .x5 ties.
function decimal(value:number):Fraction {
  const [mantissa,exponent="0"]=String(value).split("e");
  const places=(mantissa.split(".")[1]?.length??0)-Number(exponent);
  const digits=BigInt(mantissa.replace(".",""));
  return places>0 ? fraction(digits,TEN**BigInt(places)) : fraction(digits*TEN**BigInt(-places),ONE);
}
function subtract(a:Fraction,b:Fraction):Fraction {
  return fraction(a.numerator*b.denominator-b.numerator*a.denominator,a.denominator*b.denominator);
}
function add(a:Fraction,b:Fraction):Fraction {
  return fraction(a.numerator*b.denominator+b.numerator*a.denominator,a.denominator*b.denominator);
}
export function poolRatings(ratings:readonly RatingAggregate[]):PooledRating|null {
  if(!ratings.length)return null;
  let weighted:Fraction={numerator:ZERO,denominator:ONE},n=0;
  for(const row of ratings){
    const {scale_min:low,scale_max:high,mean,n:count}=row;
    if(![low,high,mean,count].every(Number.isFinite) || high<=low || mean<low || mean>high || !Number.isSafeInteger(count) || count<=0 || !Number.isSafeInteger(n+count))throw new Error("Invalid accepted rating aggregate");
    const score=subtract(decimal(mean),decimal(low)),range=subtract(decimal(high),decimal(low));
    weighted=add(weighted,fraction(score.numerator*range.denominator*BigInt(5)*BigInt(count),score.denominator*range.numerator));
    n+=count;
  }
  const result=fraction(weighted.numerator,weighted.denominator*BigInt(n));
  const value=Number(result.numerator)/Number(result.denominator);
  if(!Number.isFinite(value))throw new Error("Invalid accepted rating aggregate");
  return {value,n}; // Unrounded; presentation alone rounds to one decimal.
}
export function ratingText(value:number):string {
  if(!Number.isFinite(value) || value<0 || value>5)throw new Error("Invalid pooled rating");
  const f=decimal(value),scaled=f.numerator*TEN;
  const rounded=(scaled*BigInt(2)+f.denominator)/(f.denominator*BigInt(2));
  return `${rounded/TEN}.${rounded%TEN}`;
}
