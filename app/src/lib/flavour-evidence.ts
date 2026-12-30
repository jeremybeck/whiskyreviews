import { FAMILIES, type Family, type PhaseData } from "./whisky-data.ts";
// Approved option A: fixed wheel order breaks ties; never combine phases.
export function rankedFamilies(data: PhaseData): Family[] {
  return [...FAMILIES].sort((a,b)=>data.families[b]-data.families[a] || FAMILIES.indexOf(a)-FAMILIES.indexOf(b));
}
export function calledOutFamilies(data: PhaseData): Family[] {
  return rankedFamilies(data).filter(f=>data.total>0 && data.families[f]*4>=data.total).slice(0,3);
}
export function familyGroups(data: PhaseData, family: Family) {
  return data.notes.filter(n=>n.family===family && n.level==="subfamily" && n.count>0).map(group=>({
    ...group, tags:data.notes.filter(n=>n.level==="descriptor" && n.parent===group.id && n.count>0),
  }));
}

export function familyOtherNotes(data: PhaseData, family: Family) {
  return data.notes.filter(note=>note.family===family && note.level==="other" && note.count>0);
}
