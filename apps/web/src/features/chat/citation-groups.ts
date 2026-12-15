// One chip per cited document under an answer: citations of the same title (several passages of one document) share a
// chip such as "[2,3] Quyết định 94/…", so the sources row stays short. The chip opens the first of them.
export interface CitationChip { id: string; indexes: number[]; title: string }

export function groupCitations(citations: { id: string; index: number; title: string }[]): CitationChip[] {
  const byTitle = new Map<string, CitationChip>();
  for (const c of citations) {
    const key = c.title.trim().toLocaleLowerCase("vi");
    const chip = byTitle.get(key);
    if (chip) chip.indexes.push(c.index);
    else byTitle.set(key, { id: c.id, indexes: [c.index], title: c.title });
  }
  return [...byTitle.values()];
}
