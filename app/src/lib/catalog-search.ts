/** Bounded word distance for a no-SQL-hit fallback. Numeric/short words stay exact. */
export function distanceAtMostTwo(a:string,b:string):number {
 const left=Array.from(a),right=Array.from(b);if(Math.abs(left.length-right.length)>2)return 3;
 let previous=Array.from({length:right.length+1},(_,i)=>i);
 for(let i=1;i<=left.length;i++){
  const current=[i];let minimum=i;
  for(let j=1;j<=right.length;j++){current[j]=Math.min(current[j-1]+1,previous[j]+1,previous[j-1]+(left[i-1]===right[j-1]?0:1));minimum=Math.min(minimum,current[j]);}
  if(minimum>2)return 3;previous=current;
 }
 return Math.min(3,previous[right.length]);
}
export function closeNameDistance(tokens:readonly string[],name:string):number|null {
 if(tokens.some(t=>/[%_\\]/.test(t)))return null;
 const words=name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);let sum=0;
 for(const token of tokens){const d=Math.min(...words.map(w=>token.length<4 || /\d/.test(token) ? token===w?0:3 : distanceAtMostTwo(token,w)),3);if(d>2)return null;sum+=d;}
 return sum;
}
