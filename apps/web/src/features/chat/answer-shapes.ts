/**
 * The form an answer takes on the page. The server writes an answer as verified sentences in Markdown; here a list of amounts is
 * laid out as rows, a list of dates as a calendar, "Bước 1; Bước 2" as steps. It works on the parsed document, after the text was
 * checked and stored, and never adds, drops or reorders a word (answer-shapes.test.ts holds it to that): a list that does not
 * clearly fit a form stays the list it was.
 */
export interface HastText { type: "text"; value: string }
export interface HastElement { type: "element"; tagName: string; properties: Record<string, unknown>; children: HastNode[] }
export type HastNode = HastText | HastElement | { type: string; children?: HastNode[] };
interface Root { type: string; children: HastNode[] }

/** How the server marks a conclusion it drew from the cited rules (services/api, deduction guard). */
export const DERIVED_LABEL = "Suy ra từ quy định:";
const VALUE_MAX = 64;
const SEGMENTS_MIN = 3;
const SEGMENT_MIN_CHARS = 8;

const isElement = (node: HastNode | undefined): node is HastElement => node?.type === "element";
const isText = (node: HastNode | undefined): node is HastText => node?.type === "text";
const isCite = (node: HastNode) => isElement(node) && node.tagName === "a" && String(node.properties.href ?? "").startsWith("#nguon-");
const blank = (node: HastNode) => isText(node) && !node.value.trim();
export function textOf(node: HastNode): string {
  if (isText(node)) return node.value;
  return "children" in node && node.children ? node.children.map(textOf).join("") : "";
}
const own = (item: HastElement) => item.children.filter(child => !isCite(child)).map(textOf).join("").replace(/\s+/g, " ").trim();
const element = (tagName: string, className: string, children: HastNode[], properties: Record<string, unknown> = {}): HastElement =>
  ({ type: "element", tagName, properties: { className: [className], ...properties }, children });
const addClass = (node: HastElement, name: string) => { node.properties = { ...node.properties, className: [...[node.properties.className ?? []].flat(), name] }; };

/** Splits the children of an item after its label ("Chương trình CLC, từ K67: "), or null when it does not begin with one. */
function splitLabel(item: HastElement): [HastNode[], HastNode[]] | null {
  const at = item.children.findIndex(child => !blank(child));
  const first = item.children[at];
  if (isElement(first) && first.tagName === "strong" && /:\s*$/.test(textOf(first))) return [item.children.slice(0, at + 1), item.children.slice(at + 1)];
  if (!isText(first)) return null;
  const label = /^[^:;.]{2,70}:\s+/.exec(first.value.trimStart());
  if (!label) return null;
  const cut = first.value.length - first.value.trimStart().length + label[0].length;
  return [[...item.children.slice(0, at), { type: "text", value: first.value.slice(0, cut) }], [{ type: "text", value: first.value.slice(cut) }, ...item.children.slice(at + 1)]];
}

function isFact(item: HastElement): boolean {
  const parts = splitLabel(item);
  if (!parts) return false;
  const value = parts[1].filter(child => !isCite(child)).map(textOf).join("").trim();
  // A value a reader looks up: short, and with a figure in it. "Đối tượng: sinh viên năm cuối" stays a sentence.
  return value.length > 0 && value.length <= VALUE_MAX && /\d/.test(value);
}

const DATE = /\b(0?[1-9]|[12]\d|3[01])\/(0?[1-9]|1[0-2])\/(20\d{2})\b/;
/** The first date that says when something happens; the date of a decision or a notice does not. */
function eventDate(item: HastElement): [string, string] | null {
  const text = own(item), found = DATE.exec(text);
  if (!found) return null;
  if (/(?:quyết định|thông báo|công văn|nghị định|thông tư|kế hoạch|số)\b[^.;:]{0,60}\bngày\s*$/i.test(text.slice(0, found.index))) return null;
  return [found[1].padStart(2, "0"), `${found[2].padStart(2, "0")}/${found[3]}`];
}

const isDerived = (item: HastElement) => own(item).startsWith(DERIVED_LABEL);

/** Breaks a node list into segments wherever a text says so; the separator stays at the end of the segment before it. */
function segments(nodes: HastNode[], breaks: RegExp): HastNode[][] {
  const parts: HastNode[][] = [[]];
  for (const node of nodes) {
    if (!isText(node)) { parts[parts.length - 1].push(node); continue; }
    let from = 0;
    for (const match of node.value.matchAll(breaks)) {
      const cut = match.index + match[0].length;
      parts[parts.length - 1].push({ type: "text", value: node.value.slice(from, cut) });
      parts.push([]); from = cut;
    }
    if (from < node.value.length) parts[parts.length - 1].push({ type: "text", value: node.value.slice(from) });
  }
  return parts;
}

/** "Quy trình gồm: Bước 01 …; Bước 02 …; Bước 03 …" and "xếp vào 3 nhóm: …; …; …": one sentence, read as a list. */
function breakUp(host: HastElement): void {
  if (host.children.some(child => isElement(child) && ["ul", "ol", "p", "table"].includes(child.tagName))) return;
  let end = host.children.length;
  while (end > 0 && (isCite(host.children[end - 1]) || blank(host.children[end - 1]))) end -= 1;
  const said = host.children.slice(0, end), cites = host.children.slice(end);
  const plain = said.map(textOf).join("");
  const steps = (plain.match(/(?:^|[:;.]\s+)Bước\s+\d+/g) ?? []).length >= SEGMENTS_MIN;
  if (!steps && !/:\s[^:]*;\s[^:]*;\s/.test(plain)) return;
  const parts = segments(said, /;\s+/g);
  if (parts.length < SEGMENTS_MIN) return;
  // What stands before the colon introduces the list and is not a member of it.
  const [first, ...others] = parts;
  const opening = segments(first, steps ? /:\s+(?=Bước\s+\d)/g : /:\s+/g);
  const lead = opening.length > 1 ? opening.slice(0, -1).flat() : [];
  const members = [opening[opening.length - 1], ...others];
  if (!steps && (!lead.length || members.some(part => part.map(textOf).join("").trim().length < SEGMENT_MIN_CHARS))) return;
  members[members.length - 1] = [...members[members.length - 1], ...cites]; // the numbers of the sources stay at the end of the sentence
  host.children = [...lead, element("span", "answer-parts", members.map(part => element("span", steps ? "answer-step" : "answer-part", part)))];
}

function shapeList(list: HastElement): void {
  const items = list.children.filter((child): child is HastElement => isElement(child) && child.tagName === "li");
  const plain = items.filter(item => !isDerived(item));
  for (const item of items) if (isDerived(item)) addClass(item, "answer-derived");
  const dates = plain.map(eventDate);
  if (plain.length >= 2 && dates.every(Boolean)) {
    addClass(list, "answer-dates");
    plain.forEach((item, index) => {
      const [day, month] = dates[index]!;
      item.children = [element("span", "answer-day", [], { ariaHidden: "true", dataDay: day, dataMonth: month }), element("span", "answer-event", item.children)];
    });
  } else if (plain.length >= 2 && plain.every(isFact)) {
    addClass(list, "answer-facts");
    for (const item of plain) {
      const [label, value] = splitLabel(item)!;
      item.children = [element("span", "answer-label", label), element("span", "answer-value", value)];
    }
  } else for (const item of plain) breakUp(item);
}

const PHONE = /(?:\(?0\d{1,3}\)?[ .]?\d{3,4}[ .]?\d{3,4}|1[89]00[ .]?\d{4}(?:[ .]?\d{2})?)(?![\d/-])/g; // what stands before a match is checked apart: older Safari has no lookbehind
/** A telephone number becomes one that can be pressed. Nine to eleven digits, so an amount or a decision number is not one. */
function callable(node: HastNode): void {
  if (!isElement(node) && node.type !== "root") return;
  const host = node as HastElement;
  if (["a", "code", "pre"].includes(host.tagName)) return;
  host.children = host.children.flatMap((child): HastNode[] => {
    if (!isText(child)) { callable(child); return [child]; }
    const out: HastNode[] = []; let from = 0;
    for (const match of child.value.matchAll(PHONE)) {
      const digits = match[0].replace(/\D/g, "");
      if (/[\d./-]/.test(child.value[match.index - 1] ?? "") || digits.length < 8 || digits.length > 11 || (digits.startsWith("0") && digits.length < 10)) continue;
      out.push({ type: "text", value: child.value.slice(from, match.index) }, { type: "element", tagName: "a", properties: { href: `tel:${digits}` }, children: [{ type: "text", value: match[0] }] });
      from = match.index + match[0].length;
    }
    return from ? [...out, { type: "text", value: child.value.slice(from) }] : [child];
  });
}

const SHORT_MAX = 260;

/** `writing`: the text is still arriving, so only what cannot change any more is shaped. */
export function answerShapes({ writing = false }: { writing?: boolean } = {}) {
  return (root: Root): void => {
    const blocks = root.children.filter(isElement);
    callable(root as unknown as HastNode);
    if (writing) return;
    if (blocks.length === 1 && blocks[0].tagName === "p" && own(blocks[0]).length <= SHORT_MAX) addClass(blocks[0], "answer-short");
    for (const block of blocks) {
      if (block.tagName === "ul") shapeList(block);
      else if (block.tagName === "p") breakUp(block);
    }
  };
}
