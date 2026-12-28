// Build the graduation thesis (.docx) from docs/thesis/src/*.md.
// Run: node docs/thesis/tools/build_docx.cjs   (needs NODE_PATH pointing at a node_modules that has `docx`)
// Layout: form ĐATN-14 of QĐ 483/QĐ-ĐHXDHN (20/3/2026): hard cover, inner cover, two remark pages, summary (one page), assignment
// form ĐATN-01, preface (page i), declaration, contents, lists, then page 1. Times New Roman 13, 1.3 lines.
// meta.json "parts" says which source file goes where: summary | front | main | appendix.
// Markdown dialect (block level):
//   # CHƯƠNG III. TITLE           chapter (new page, numbering scope for figures/tables/equations: Hình 3.1)
//   # LỜI NÓI ĐẦU                 unnumbered title, in the table of contents
//   # TÓM TẮT {.notoc}            unnumbered title left out of the generated contents (the form lists it without a page)
//   ## 3.1 Title / ### 3.1.1 / #### Title   section levels (numbers are written by hand)
//   ![Caption](figures/x.png){#fig:label w=14}   figure, caption below, w in cm
//   Bảng: Caption {#tbl:label widths=20,40,40}    caption line directly above a pipe table
//   $$ latex $$ {#eq:label}                      display equation, numbered (n.m)
//   ```lang ... ```                               code block (optional caption line "Mã: Caption" above)
//   - item / 1. item                              lists (two-space indent = nested)
//   > text                                        indented note paragraph (no first-line indent)
//   => text                                       signature line, centred in the right half of the page
//   = text                                        plain line without first-line indent
//   \\form{nhat-ky}                               the empty diary form ĐATN-02
//   \newpage                                      page break
// Inline: **bold**, *italic*, `code`, [@key] or [@a; @b] citations (IEEE order of first use),
//         @fig:x / @tbl:x / @eq:x cross references.
"use strict";
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");
const crypto = require("crypto");
const D = require("docx");
const {
  Document, Packer, Paragraph, TextRun, ImageRun, Table, TableRow, TableCell, WidthType, ShadingType,
  AlignmentType, HeadingLevel, PageBreak, TableOfContents, StyleLevel, Footer, PageNumber, NumberFormat,
  LevelFormat, TabStopType, BorderStyle, LineRuleType, VerticalAlign, SectionType, TableLayoutType,
  PageBorderDisplay, PageBorderOffsetFrom, TextDirection, HeightRule, VerticalAlignSection,
} = D;

const ROOT = path.resolve(__dirname, "..");
const SRC = path.join(ROOT, "src");
const BUILD = path.join(ROOT, "build");
const meta = JSON.parse(fs.readFileSync(path.join(SRC, "meta.json"), "utf8"));
// Điều 9.4: [Đợt]_[Khoa]_[Ngành]_[MãSV]_[HọTên]_[Loại]_[YYYYMMDD]_v[n]; the batch is written once the faculty announces it.
const FILE = [meta.batch || "DATN", meta.facultyCode, meta.majorCode, meta.student.id, meta.student.fileName, "Baocao", meta.fileDate, `v${meta.fileVersion}`].join("_");
const OUT = process.argv[2] || path.join(ROOT, "build", `${FILE}.docx`);
const PY = process.env.THESIS_PY || "E:/thesis-tools/venv/Scripts/python.exe";
fs.mkdirSync(path.join(BUILD, "eq"), { recursive: true });

// ---------- page geometry (A4) ----------
const CM = 567; // twips per cm
const PAGE = { width: 11906, height: 16838 };
const MARGIN = { top: 1440, bottom: 1440, left: 1440, right: 1440, header: 708, footer: 567 };
const TEXT_W = PAGE.width - MARGIN.left - MARGIN.right; // 9026 dxa
const PX_PER_CM = 96 / 2.54;
const FONT = "Times New Roman";
const BODY = 26; // half-points = 13 pt (form ĐATN-14)
const CAPTION = 24;
const LINE = { line: 312, lineRule: LineRuleType.AUTO }; // 1.3 lines

const refs = JSON.parse(fs.readFileSync(path.join(SRC, "refs.json"), "utf8"));

// ---------- load sources ----------
const order = Object.values(meta.parts).flat();
const docs = order.map((f) => ({ file: f, lines: fs.readFileSync(path.join(SRC, f), "utf8").replace(/\r\n/g, "\n").split("\n") }));

// ---------- pass 1: numbering of figures, tables, equations; citation order ----------
const labels = {}; // label -> "3.1"
const citeOrder = [];
const ROMAN = { I: 1, II: 2, III: 3, IV: 4, V: 5, VI: 6, VII: 7, VIII: 8 };
function chapterKey(line) {
  let m = line.match(/^#\s+CHƯƠNG\s+([IVX]+)\./i);
  if (m) return String(ROMAN[m[1].toUpperCase()]);
  m = line.match(/^#\s+PHỤ LỤC\s+([A-Z])/i);
  if (m) return m[1];
  return null;
}
for (const d of docs) {
  let chap = null;
  const count = { fig: 0, tbl: 0, eq: 0, code: 0 };
  for (const line of d.lines) {
    const k = line.startsWith("# ") ? chapterKey(line) : null;
    if (line.startsWith("# ") && k) { chap = k; count.fig = count.tbl = count.eq = count.code = 0; }
    let m;
    if ((m = line.match(/^!\[.*?\]\(.*?\)\{([^}]*)\}\s*$/)) || line.match(/^!\[.*?\]\(.*?\)\s*$/)) {
      count.fig++;
      const lab = m && (m[1].match(/#(fig:[\w-]+)/) || [])[1];
      if (lab) labels[lab] = `${chap}.${count.fig}`;
    } else if ((m = line.match(/^Bảng:\s*(.*)$/))) {
      count.tbl++;
      const lab = (m[1].match(/#(tbl:[\w-]+)/) || [])[1];
      if (lab) labels[lab] = `${chap}.${count.tbl}`;
    } else if ((m = line.match(/^\$\$(.*)\$\$\s*(\{[^}]*\})?\s*$/))) {
      count.eq++;
      const lab = ((m[2] || "").match(/#(eq:[\w-]+)/) || [])[1];
      if (lab) labels[lab] = `${chap}.${count.eq}`;
    }
    for (const c of line.matchAll(/\[(@[^\]]+)\]/g)) {
      for (const key of c[1].split(";").map((s) => s.trim().replace(/^@/, ""))) {
        if (!refs[key]) throw new Error(`unknown citation key: ${key} in ${d.file}`);
        if (!citeOrder.includes(key)) citeOrder.push(key);
      }
    }
  }
}
const citeNo = Object.fromEntries(citeOrder.map((k, i) => [k, i + 1]));

// ---------- equations: render LaTeX to PNG with matplotlib mathtext ----------
const eqJobs = [];
function eqFile(tex) {
  const h = crypto.createHash("sha1").update(tex).digest("hex").slice(0, 12);
  const f = path.join(BUILD, "eq", `${h}.png`);
  if (!fs.existsSync(f)) eqJobs.push({ tex, out: f });
  return f;
}
for (const d of docs) for (const line of d.lines) {
  const m = line.match(/^\$\$(.*)\$\$/);
  if (m) eqFile(m[1].trim());
}
if (eqJobs.length) {
  const jobs = path.join(BUILD, "eq", "jobs.json");
  fs.writeFileSync(jobs, JSON.stringify(eqJobs));
  execFileSync(PY, [path.join(__dirname, "render_eq.py"), jobs], { stdio: "inherit" });
}

// Inline math ($...$): a small subset of LaTeX rendered as text runs (italic letters, roman \mathrm{}, sub/superscripts).
function mathRuns(tex, base) {
  const src = tex.replace(/\\ldots/g, "…").replace(/\\cdot/g, "·").replace(/\\,/g, "\u2009").replace(/\\in\b/g, "∈").replace(/\\oplus/g, "⊕")
    .replace(/\\sqrt\{([^}]*)\}/g, "√$1").replace(/\\times/g, "×").replace(/\\le\b/g, "≤").replace(/\\ge\b/g, "≥");
  const out = [];
  let i = 0;
  const group = () => { if (src[i] === "{") { const j = src.indexOf("}", i); const g = src.slice(i + 1, j); i = j + 1; return g; } return src[i++]; };
  while (i < src.length) {
    if (src.startsWith("\\mathrm{", i)) { i += 7; out.push(new TextRun({ text: group(), ...base })); continue; }
    const c = src[i];
    if (c === "_" || c === "^") { i++; const g = group().replace(/\\mathrm\{([^}]*)\}/g, "$1"); out.push(new TextRun({ text: g, ...base, italics: /^[A-Za-z]+$/.test(g), [c === "_" ? "subScript" : "superScript"]: true })); continue; }
    let j = i; while (j < src.length && !"_^".includes(src[j]) && !src.startsWith("\\mathrm{", j)) j++;
    out.push(new TextRun({ text: src.slice(i, j), ...base, italics: true })); i = j;
  }
  return out;
}

// ---------- inline formatting ----------
// A long path may break after "/" or "_" (zero-width space), so that it does not stretch the justified line before it.
const breakable = (code) => (code.length < 24 ? code : code.replace(/([/_])(?=[^/_]{3})/g, "$1\u200B"));
// The same for a code or a table name in plain text, such as SEMANTIC_UNSUPPORTED or knowledge_release_member.
const plain = (text) => text.replace(/\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/g, (code) => (code.length < 14 ? code : code.replace(/_/g, "_\u200B")));
// A paragraph that announces a list (it ends with a colon, or is only a bold label) stays on the page where the list starts.
const announces = (text) => /:\**$/.test(text.trim()) || /^\*\*[^*]+\*\*$/.test(text.trim());

function runs(text, base = {}) {
  const out = [];
  // tokens: **b**, *i*, `c`, [@cite], @fig:x refs, [text](url)
  const re = /(\$[^$\s][^$]*\$|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[@[^\]]+\]|@(?:fig|tbl|eq):[\w-]+|\[[^\]]+\]\([^)]+\))/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > last) out.push(new TextRun({ text: plain(text.slice(last, m.index)), ...base }));
    const t = m[0];
    if (t.startsWith("$")) out.push(...mathRuns(t.slice(1, -1), base));
    else if (t.startsWith("**")) out.push(...runs(t.slice(2, -2), { ...base, bold: true }));
    else if (t.startsWith("`")) out.push(new TextRun({ text: breakable(t.slice(1, -1)), ...base, font: "Consolas", size: Math.round((base.size || BODY) * 0.9) }));
    else if (t.startsWith("[@")) {
      const nums = t.slice(1, -1).split(";").map((s) => citeNo[s.trim().replace(/^@/, "")]);
      out.push(new TextRun({ text: "[" + nums.join(", ") + "]", ...base }));
    } else if (t.startsWith("@")) {
      const kind = t.slice(1, 4);
      const n = labels[t.slice(1)];
      if (!n) throw new Error(`unknown cross reference ${t}`);
      const word = kind === "fig" ? "Hình " + n : kind === "tbl" ? "Bảng " + n : "(" + n + ")";
      out.push(new TextRun({ text: word, ...base }));
    } else if (t.startsWith("[")) {
      const mm = t.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      out.push(new TextRun({ text: mm[1], ...base }));
    } else out.push(...runs(t.slice(1, -1), { ...base, italics: true }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: plain(text.slice(last)), ...base }));
  return out;
}

// ---------- block builders ----------
const body = (text, opts = {}) => new Paragraph({
  keepNext: announces(text) || undefined,
  alignment: AlignmentType.JUSTIFIED, spacing: { ...LINE, before: 0, after: 0 },
  indent: opts.noIndent ? undefined : { firstLine: CM }, children: runs(text, opts.run || {}),
});
const centered = (children, opts = {}) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { ...LINE, before: opts.before || 0, after: opts.after || 0 }, children, keepNext: opts.keepNext, style: opts.style });

function figure(caption, file, attrs, chapNo, idx) {
  const abs = path.join(ROOT, file);
  if (!fs.existsSync(abs)) throw new Error(`missing figure ${file}`);
  const buf = fs.readFileSync(abs);
  const ext = path.extname(abs).slice(1).toLowerCase().replace("jpeg", "jpg");
  let w = 0, h = 0;
  if (ext === "png") { w = buf.readUInt32BE(16); h = buf.readUInt32BE(20); }
  else { // jpg: find SOF marker
    let i = 2;
    while (i < buf.length) { const mk = buf[i + 1]; const len = buf.readUInt16BE(i + 2); if (mk >= 0xc0 && mk <= 0xc3) { h = buf.readUInt16BE(i + 5); w = buf.readUInt16BE(i + 7); break; } i += 2 + len; }
  }
  const wantCm = Math.min(parseFloat((attrs.match(/w=([\d.]+)/) || [])[1] || "15"), 15.9);
  let wpx = wantCm * PX_PER_CM, hpx = (wpx * h) / w;
  const maxH = 22 * PX_PER_CM; // leave room for the caption on the page
  if (hpx > maxH) { hpx = maxH; wpx = (hpx * w) / h; }
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 }, keepNext: true, children: [new ImageRun({ type: ext, data: buf, transformation: { width: Math.round(wpx), height: Math.round(hpx) }, altText: altText(caption) })] }),
    new Paragraph({ style: "ChuThichHinh", children: runs(`Hình ${chapNo}.${idx}: ${caption}`) }),
  ];
}

// Text for screen readers: the caption without its markup.
function altText(caption) {
  const text = caption.replace(/[`*]/g, "");
  return { name: text, title: text, description: text };
}

function parseTable(rows) {
  const cells = (r) => r.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
  const header = cells(rows[0]);
  const aligns = cells(rows[1]).map((c) => (c.endsWith(":") && c.startsWith(":") ? "c" : c.endsWith(":") ? "r" : "l"));
  return { header, aligns, body: rows.slice(2).map(cells) };
}
function table(t, attrs) {
  const n = t.header.length;
  let widths = ((attrs.match(/widths=([\d,.]+)/) || [])[1] || "").split(",").filter(Boolean).map(Number);
  if (widths.length !== n) {
    // proportional to the longest cell text, clamped
    const len = t.header.map((h, i) => Math.max(h.length, ...t.body.map((r) => (r[i] || "").length)));
    widths = len.map((l) => Math.min(Math.max(Math.sqrt(l), 2.2), 9));
  }
  const sum = widths.reduce((a, b) => a + b, 0);
  const cw = widths.map((x) => Math.floor((x / sum) * TEXT_W));
  cw[cw.length - 1] += TEXT_W - cw.reduce((a, b) => a + b, 0);
  const border = { style: BorderStyle.SINGLE, size: 4, color: "000000" };
  const borders = { top: border, bottom: border, left: border, right: border };
  // keep: the header stays with the first rows, else LibreOffice drops the rows that follow a header left alone at the foot of a page.
  const mkCell = (text, i, head, keep, span) => new TableCell({
    width: { size: span ? TEXT_W : cw[i], type: WidthType.DXA }, columnSpan: span, borders, verticalAlign: VerticalAlign.CENTER,
    shading: head ? { fill: "E7E6E6", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 40, bottom: 40, left: 90, right: 90 },
    children: text.split("<br>").map((part) => new Paragraph({
      alignment: head ? AlignmentType.CENTER : t.aligns[i] === "c" ? AlignmentType.CENTER : t.aligns[i] === "r" ? AlignmentType.RIGHT : AlignmentType.LEFT,
      spacing: { line: 264, lineRule: LineRuleType.AUTO, before: 0, after: 0 }, keepNext: keep || undefined,
      children: runs(part, { size: 22, bold: head || undefined }),
    })),
  });
  return new Table({
    width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: cw, layout: TableLayoutType.FIXED,
    rows: [
      new TableRow({ tableHeader: true, cantSplit: true, children: t.header.map((h, i) => mkCell(h, i, true, true)) }),
      // A row with only its first cell filled names the group below it: one cell across the table, kept with the next row.
      ...t.body.map((r, ri) => new TableRow({ cantSplit: true, children: n > 1 && r[0] && r.slice(1).every((c) => !c)
        ? [mkCell(r[0], 0, false, ri < t.body.length - 1, n)]
        : t.header.map((_, i) => mkCell(r[i] || "", i, false, ri === 0 && t.body.length > 1)) })),
    ],
  });
}

function equation(tex, attrs, chapNo, idx) {
  const f = eqFile(tex);
  const buf = fs.readFileSync(f);
  const w = buf.readUInt32BE(16), h = buf.readUInt32BE(20);
  const scale = 96 / 300; // rendered at 300 dpi
  return new Paragraph({
    tabStops: [{ type: TabStopType.CENTER, position: Math.round(TEXT_W / 2) }, { type: TabStopType.RIGHT, position: TEXT_W - 20 }],
    spacing: { before: 120, after: 120 }, indent: { firstLine: 0 },
    children: [new TextRun({ children: [new D.Tab()] }), new ImageRun({ type: "png", data: buf, transformation: { width: Math.round(w * scale), height: Math.round(h * scale) }, altText: altText(`Công thức ${chapNo}.${idx}`) }), new TextRun({ children: [new D.Tab(), `(${chapNo}.${idx})`] })],
  });
}

function codeBlock(lines) {
  return lines.map((l, i) => new Paragraph({
    shading: { fill: "F2F2F2", type: ShadingType.CLEAR, color: "auto" },
    indent: { left: 284, right: 284 },
    spacing: { line: 240, lineRule: LineRuleType.AUTO, before: i === 0 ? 120 : 0, after: i === lines.length - 1 ? 120 : 0 },
    keepNext: i < lines.length - 1, keepLines: true,
    children: [new TextRun({ text: l.replace(/\t/g, "    ") || " ", font: "Consolas", size: 18 })],
  }));
}

function listItem(text, ordered, level) {
  return new Paragraph({ keepNext: announces(text) || undefined,
    numbering: { reference: ordered ? "num" : "bullet", level, instance: ordered ? ordered.instance : undefined },
    alignment: AlignmentType.JUSTIFIED, spacing: { ...LINE, before: 0, after: 0 }, children: runs(text),
  });
}

// ---------- convert a markdown file to docx children ----------
let numInstance = 0;
function convert(lines) {
  const out = [];
  let chapNo = null;
  const count = { fig: 0, tbl: 0, eq: 0 };
  let para = [];
  const flush = () => { if (para.length) { out.push(body(para.join(" "))); para = []; } };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;
    if (/^\s*$/.test(line)) { flush(); continue; }
    if (line.startsWith("<!--")) { flush(); while (i < lines.length && !lines[i].includes("-->")) i++; continue; }
    if (line.trim() === "\\newpage") { flush(); out.push(new Paragraph({ children: [new PageBreak()] })); continue; }
    if ((m = line.match(/^(#{1,4})\s+(.*)$/))) {
      flush();
      const level = m[1].length;
      const notoc = /\{\.notoc\}\s*$/.test(m[2]);
      const title = m[2].replace(/\s*\{\.\w+\}\s*$/, "");
      if (level === 1 && notoc) { out.push(listTitle(title.toUpperCase(), false)); continue; }
      if (level === 1) {
        const k = chapterKey(line);
        if (k) { chapNo = k; count.fig = count.tbl = count.eq = 0; }
        out.push(new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun({ text: title.toUpperCase() })] }));
      } else {
        const hl = [null, null, HeadingLevel.HEADING_2, HeadingLevel.HEADING_3, HeadingLevel.HEADING_4][level];
        out.push(new Paragraph({ heading: hl, children: runs(title) }));
      }
      continue;
    }
    if ((m = line.match(/^!\[(.*?)\]\((.*?)\)(\{([^}]*)\})?\s*$/))) {
      flush(); count.fig++;
      out.push(...figure(m[1], m[2], m[4] || "", chapNo, count.fig));
      continue;
    }
    if ((m = line.match(/^Bảng:\s*(.*?)\s*(\{([^}]*)\})?\s*$/))) {
      flush(); count.tbl++;
      const attrs = m[3] || "";
      out.push(new Paragraph({ style: "ChuThichBang", keepNext: true, children: runs(`Bảng ${chapNo}.${count.tbl}: ${m[1]}`) }));
      const rows = [];
      while (i + 1 < lines.length && !lines[i + 1].trim()) i++;
      while (i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) rows.push(lines[++i]);
      if (rows.length < 2) throw new Error(`table caption without table: ${m[1]}`);
      out.push(table(parseTable(rows), attrs));
      out.push(new Paragraph({ spacing: { before: 0, after: 60 }, children: [] }));
      continue;
    }
    if ((m = line.match(/^\$\$(.*)\$\$\s*(\{[^}]*\})?\s*$/))) {
      flush(); count.eq++;
      out.push(equation(m[1].trim(), m[2] || "", chapNo, count.eq));
      continue;
    }
    if ((m = line.match(/^Mã:\s*(.*)$/))) {
      flush();
      out.push(new Paragraph({ style: "ChuThichMa", keepNext: true, children: runs(m[1]) }));
      continue;
    }
    if (line.startsWith("```")) {
      flush();
      const code = [];
      while (i + 1 < lines.length && !lines[i + 1].startsWith("```")) code.push(lines[++i]);
      i++;
      out.push(...codeBlock(code));
      continue;
    }
    if ((m = line.match(/^(\s*)([-*]|\d+\.)\s+(.*)$/))) {
      flush();
      const ordered = /\d/.test(m[2]);
      const startNew = ordered && !(i > 0 && /^(\s*)\d+\.\s/.test(lines[i - 1]) || (i > 0 && /^\s+[-*\d]/.test(lines[i - 1])));
      if (startNew) numInstance++;
      out.push(listItem(m[3], ordered ? { instance: numInstance } : null, Math.min(Math.floor(m[1].length / 2), 2)));
      continue;
    }
    if ((m = line.match(/^=>\s*(.*)$/))) {
      flush();
      out.push(new Paragraph({ alignment: AlignmentType.CENTER, indent: { left: Math.round(TEXT_W / 2) }, spacing: { ...LINE, before: 0, after: 0 }, children: runs(m[1]) }));
      continue;
    }
    if ((m = line.match(/^=\s+(.*)$/))) { flush(); out.push(body(m[1], { noIndent: true })); continue; }
    if ((m = line.match(/^\\form\{([\w-]+)\}\s*$/))) { flush(); out.push(...FORMS[m[1]]()); continue; }
    if (line.startsWith("> ")) {
      flush();
      out.push(new Paragraph({ alignment: AlignmentType.JUSTIFIED, indent: { left: CM, right: CM }, spacing: { ...LINE }, children: runs(line.slice(2), { italics: true }) }));
      continue;
    }
    if (line.startsWith("|")) throw new Error(`table without "Bảng:" caption near: ${line.slice(0, 60)}`);
    para.push(line.trim());
  }
  flush();
  return out;
}

// ---------- front matter pieces ----------
const T = (text, size, bold = true, opts = {}) => new TextRun({ text, size: size * 2, bold, font: FONT, ...opts });
const single = { line: 264, lineRule: LineRuleType.AUTO, before: 0, after: 0 };
const NONE = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const NO_BORDERS = { top: NONE, bottom: NONE, left: NONE, right: NONE };
const THIN = { style: BorderStyle.SINGLE, size: 4, color: "000000" };
const BOX = { top: THIN, bottom: THIN, left: THIN, right: THIN };
const dotsLine = (indent = 0) => new Paragraph({ spacing: { ...LINE }, indent: { left: indent }, tabStops: [{ type: TabStopType.RIGHT, position: TEXT_W, leader: "dot" }], children: [new TextRun("\t")] });

// The rule under "TRƯỜNG ĐẠI HỌC …" is a paragraph border, narrowed by indents.
const rule = (side, after = 0) => new Paragraph({ indent: { left: side, right: side }, spacing: { line: 60, lineRule: LineRuleType.EXACT, before: 40, after }, border: { top: { style: BorderStyle.SINGLE, size: 6, color: "000000", space: 1 } }, children: [] });

function logo(cm, before, after) {
  const buf = fs.readFileSync(path.join(ROOT, "figures", "logo-huce.png"));
  const w = buf.readUInt32BE(16), h = buf.readUInt32BE(20), px = cm * PX_PER_CM;
  return new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before, after }, children: [new ImageRun({ type: "png", data: buf, transformation: { width: Math.round(px), height: Math.round((px * h) / w) }, altText: altText("Logo Trường Đại học Xây dựng Hà Nội") })] });
}

// Both covers follow the pictures in form ĐATN-14; only the inner one names the supervisor, the student number and the class.
function coverPage(inner) {
  const c = (children, before = 0, after = 0) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { line: 288, lineRule: LineRuleType.AUTO, before, after }, children });
  const p = [];
  p.push(c([T("BỘ GIÁO DỤC VÀ ĐÀO TẠO", 14, false)], 60));
  p.push(c([T("TRƯỜNG ĐẠI HỌC XÂY DỰNG HÀ NỘI", 14)]));
  p.push(rule(2700));
  p.push(logo(2.4, 560, 440));
  p.push(c([T(meta.student.name, 15)], 0, inner ? 760 : 1000));
  for (const l of meta.coverTitleLines) p.push(c([T(l.toLocaleUpperCase("vi"), 16)])); // capitals, as in the form's pictures
  p.push(c([T(`(${meta.titleEn})`, 13, false)], 160));
  p.push(c([T("ĐỒ ÁN TỐT NGHIỆP", 18)], inner ? 700 : 1100, 200));
  p.push(c([T(`Ngành ${meta.major}`, 14)]));
  p.push(c([T(`Chuyên ngành ${meta.specialisation}`, 14)]));
  if (inner) {
    const row = (k, v, before = 0) => new Paragraph({ spacing: { ...LINE, before }, indent: { left: Math.round(2.6 * CM) }, children: [T(k + " ", 13, false), T(v, 13, false)] });
    p.push(row("Giảng viên hướng dẫn:", meta.supervisorTitle ? `${meta.supervisorTitle} ${meta.supervisor}` : meta.supervisor, 900));
    p.push(row("Sinh viên thực hiện:", meta.student.name));
    p.push(row("Mã số sinh viên:", meta.student.id));
    p.push(row("Lớp:", meta.student.class));
  }
  return p;
}
const coverFooter = () => new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [T(`Hà Nội – ${meta.year}`, 14)] })] });
const frame = () => {
  const b = { style: BorderStyle.THIN_THICK_SMALL_GAP, size: 24, space: 22, color: "000000" };
  const e = { style: BorderStyle.THICK_THIN_SMALL_GAP, size: 24, space: 22, color: "000000" };
  return { pageBorders: { display: PageBorderDisplay.ALL_PAGES, offsetFrom: PageBorderOffsetFrom.PAGE }, pageBorderTop: e, pageBorderLeft: e, pageBorderBottom: b, pageBorderRight: b };
};

// A page that the signed remark replaces.
const remarkPage = (who) => [listTitle(`NHẬN XÉT CỦA NGƯỜI ${who}`, false)];

const HEAD_W = Math.round(TEXT_W * 0.46);
function formHead(code, title, newPage = true) {
  const cell = (w, children) => new TableCell({ width: { size: w, type: WidthType.DXA }, borders: NO_BORDERS, children });
  const c = (children, spacing = single) => new Paragraph({ alignment: AlignmentType.CENTER, spacing, children });
  return [
    new Paragraph({ alignment: AlignmentType.RIGHT, pageBreakBefore: newPage, spacing: single, children: [T(code, 11, true, { italics: true })] }),
    new Table({ width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: [HEAD_W, TEXT_W - HEAD_W], layout: TableLayoutType.FIXED, borders: { ...NO_BORDERS, insideHorizontal: NONE, insideVertical: NONE }, rows: [new TableRow({ children: [
      cell(HEAD_W, [c([T("TRƯỜNG ĐẠI HỌC XÂY DỰNG HÀ NỘI", 10.5, false)]), c([T(`KHOA ${meta.faculty.toUpperCase()}`, 11)]), rule(1200)]),
      cell(TEXT_W - HEAD_W, [c([T("CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM", 10.5)]), c([T("Độc lập - Tự do - Hạnh phúc", 12)]), rule(1300)]),
    ] })] }),
    c([T(title, 14)], { ...single, before: 120, after: 20 }),
    c([T("(Mẫu ban hành kèm theo Quyết định số 483/QĐ-ĐHXDHN ngày 20 tháng 3 năm 2026 của Hiệu trưởng Trường Đại học Xây dựng Hà Nội)", 11, false, { italics: true })], { ...single, after: 100 }),
  ];
}
function formTable(widths, rows, opts = {}) {
  const sum = widths.reduce((x, y) => x + y, 0);
  const cw = widths.map((x) => Math.round((x / sum) * TEXT_W));
  return new Table({ width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: cw, layout: TableLayoutType.FIXED, rows: rows.map((r, ri) => {
    let col = 0;
    return new TableRow({ cantSplit: true, height: opts.height && ri >= (opts.from || 0) ? { value: opts.height, rule: HeightRule.ATLEAST } : undefined, children: r.map((cellSpec) => {
      const spec = typeof cellSpec === "string" ? { text: cellSpec } : cellSpec;
      const span = spec.span || 1;
      const w = cw.slice(col, col + span).reduce((x, y) => x + y, 0);
      col += span;
      return new TableCell({ width: { size: w, type: WidthType.DXA }, columnSpan: span, borders: BOX, verticalAlign: VerticalAlign.CENTER, margins: { top: 20, bottom: 20, left: 80, right: 60 },
        children: (spec.text || "").split("<br>").map((t) => new Paragraph({ keepNext: spec.keepNext, alignment: spec.center ? AlignmentType.CENTER : AlignmentType.LEFT, spacing: single, children: runs(t, { size: (opts.size || 12) * 2, bold: spec.bold || undefined }) })) });
    }) });
  }) });
}
const signRow = (names) => new Table({ width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: names.map(() => Math.floor(TEXT_W / names.length)), layout: TableLayoutType.FIXED, borders: { ...NO_BORDERS, insideHorizontal: NONE, insideVertical: NONE },
  rows: [new TableRow({ children: names.map((n) => new TableCell({ width: { size: Math.floor(TEXT_W / names.length), type: WidthType.DXA }, borders: NO_BORDERS, children: [
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { ...single, before: 60 }, children: [T(n, 12)] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: single, children: [T("(Ký, ghi rõ họ tên)", 12, false)] })] })) })] });

function assignmentPage() {
  const st = meta.student, a = meta.assignment;
  const h = (text) => new Paragraph({ spacing: { ...single, before: 40, after: 0 }, keepNext: true, children: [T(text, 11)] });
  const item = (text) => new Paragraph({ alignment: AlignmentType.JUSTIFIED, indent: { left: 200, hanging: 200 }, spacing: single, children: [T("- ", 11, false), ...runs(text, { size: 22 })] });
  return [
    ...formHead("Mẫu ĐATN-01", "NHIỆM VỤ ĐỒ ÁN TỐT NGHIỆP"),
    formTable([25, 28, 21, 26], [
      ["Họ và tên sinh viên:", st.name, "Mã SV:", st.id],
      ["Lớp:", st.class, "Khóa:", st.cohort],
      ["Ngành/Chuyên ngành:", `${meta.major}/ ${meta.specialisation}`, "Hệ đào tạo:", a.mode],
      ["Tên đề tài ĐATN:", { text: meta.titleLines.join(" "), span: 3 }],
      ["Khoa:", meta.faculty, "Nhóm chuyên môn:", a.group],
      ["GV hướng dẫn:", meta.supervisorTitle ? `${meta.supervisorTitle} ${meta.supervisor}` : meta.supervisor, "Email/ĐT:", a.supervisorContact],
      ["GV đồng hướng dẫn (nếu có):", a.coSupervisor, "Email/ĐT:", ""],
      ["Doanh nghiệp/đơn vị phối hợp (nếu có):", a.partner, "Địa điểm thực hiện:", a.place],
      ["Thời gian thực hiện:", a.period, "Đợt ĐATN:", meta.batch || ""],
    ], { size: 11 }),
    h("1. Mục tiêu và yêu cầu của ĐATN:"), ...a.goals.map(item),
    h("2. Phạm vi, nội dung công việc và sản phẩm cần nộp:"), ...a.scope.map(item),
    h("3. Dữ liệu đầu vào, giả thiết, tiêu chuẩn/quy chuẩn, phần mềm/công cụ sử dụng (nếu có):"), ...a.inputs.map(item),
    h("4. Kế hoạch/mốc tiến độ dự kiến:"),
    formTable([8, 48, 24, 20], [[{ text: "STT", center: true, bold: true }, { text: "Kế hoạch*", bold: true }, { text: "Thời gian (Mốc)", bold: true }, { text: "Ghi chú", bold: true }],
      ...a.plan.map((r, i) => [{ text: String(i + 1), center: true }, r[0], r[1], r[2] || ""])], { size: 11 }),
    new Paragraph({ spacing: { ...single, after: 0 }, children: [T("*Khối lượng/sản phẩm dự kiến đạt được tại các mốc.", 11, false, { italics: true })] }),
    signRow(["Sinh viên", "GV hướng dẫn", "Chủ tịch Hội đồng"]),
  ];
}

// The diary ĐATN-02 is kept by the student and signed every week; the report only carries the empty form it is bound in place of.
const FORMS = {
  "nhat-ky": () => {
    const st = meta.student, head = (t) => ({ text: t, center: true, bold: true });
    const week = (n) => [
      [{ text: `Tuần ${n}: ....../...... - ....../......`, span: 8, center: true, bold: true, keepNext: true }],
      ["Làm việc độc lập", "", "", "", "", "", "", "Sinh viên<br><br>GVHD/ đồng HD"],
      ["Làm việc theo nhóm", "", "", "", "", "", "", "Sinh viên<br><br>GVHD/ đồng HD"],
    ];
    return [
      ...formHead("Mẫu ĐATN-02", "NHẬT KÝ THỰC HIỆN ĐATN", false), // under the heading of its appendix
      formTable([26, 34, 14, 26], [
        ["Họ và tên SV:", st.name, "Mã SV:", st.id],
        ["Tên đề tài:", meta.titleLines.join(" "), "Đợt:", meta.batch || ""],
        ["GVHD:", meta.supervisorTitle ? `${meta.supervisorTitle} ${meta.supervisor}` : meta.supervisor, "Đơn vị:", `Khoa ${meta.faculty}`],
        ["GV đồng hướng dẫn (nếu có):", "", "Đơn vị:", ""],
      ], { size: 11.5 }),
      new Paragraph({ spacing: { before: 0, after: 80 }, children: [] }),
      formTable([11, 9, 16, 15, 14, 14, 13, 11], [
        [head("Loại công việc"), head("Thời gian làm việc"), head("Nhiệm vụ được giao"), head("Kết quả thực hiện"), head("Kiến thức/ kỹ năng áp dụng"), head("Các vấn đề cần bổ sung, chỉnh sửa"), head("Tự đánh giá & rút kinh nghiệm"), head("Chữ ký")],
        ...week(1), ...week(2), ...week(3),
      ], { size: 10 }),
    ];
  },
};

function listTitle(text, inToc = true) {
  // Titles left out of the generated contents (remarks, summary: the form lists them without a page number) use a look-alike style.
  return inToc ? new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun(text)] })
    : new Paragraph({ style: "TieuDeRieng", pageBreakBefore: true, children: [new TextRun(text)] });
}

const tsv = (name) => fs.readFileSync(path.join(SRC, name), "utf8").replace(/\r/g, "").split("\n").filter((l) => l.trim() && !l.startsWith("#")).map((l) => l.split("\t"));
const subTitle = (text) => new Paragraph({ spacing: { ...LINE, before: 200, after: 100 }, keepNext: true, children: [new TextRun({ text, bold: true })] });
function symbolsAndAbbreviations() {
  const symbols = { header: ["Ký hiệu", "Ý nghĩa", "Nơi dùng"], aligns: ["l", "l", "l"], body: tsv("symbols.tsv") };
  const rows = tsv("abbreviations.tsv").sort((x, y) => x[0].localeCompare(y[0], "vi"));
  const abbr = { header: ["Chữ viết tắt", "Tên đầy đủ (tiếng Anh)", "Ý nghĩa"], aligns: ["l", "l", "l"], body: rows };
  return [listTitle("DANH SÁCH CÁC KÝ HIỆU, CHỮ VIẾT TẮT"), subTitle("Ký hiệu"), table(symbols, "widths=18,58,24"), subTitle("Chữ viết tắt"), table(abbr, "widths=18,42,40")];
}

function references() {
  const out = [new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("TÀI LIỆU THAM KHẢO")] })];
  const unused = Object.keys(refs).filter((k) => !citeNo[k]);
  if (unused.length) console.warn("references never cited:", unused.join(", "));
  for (const key of citeOrder) {
    out.push(new Paragraph({
      alignment: AlignmentType.LEFT, spacing: { line: 288, lineRule: LineRuleType.AUTO, after: 60 }, // justified lines tear apart around long addresses
      indent: { left: 680, hanging: 680 }, tabStops: [{ type: TabStopType.LEFT, position: 680 }],
      children: [new TextRun(`[${citeNo[key]}]\t`), ...runs(refs[key])],
    }));
  }
  return out;
}

// ---------- assemble ----------
const footer = (fmt) => new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], size: BODY })] })] });
const part = (name) => meta.parts[name].flatMap((f) => convert(docs.find((d) => d.file === f).lines));
const summary = part("summary"), front = part("front"), main = part("main"), appendix = part("appendix");
// The form lists these four without a page number: their pages carry none.
const unnumbered = ["Nhận xét của người hướng dẫn", "Nhận xét của người phản biện", "Tóm tắt", "Nhiệm vụ đồ án tốt nghiệp"];
const tocBlock = [
  listTitle("MỤC LỤC"),
  new Paragraph({ spacing: LINE, children: [] }), // the form asks for two empty lines here; the heading's own space is the second
  ...unnumbered.map((t) => new Paragraph({ spacing: { ...LINE, before: 0, after: 0 }, children: [new TextRun(t)] })),
  new TableOfContents("Mục lục", { hyperlink: true, headingStyleRange: "1-3" }),
];
const lists = [
  listTitle("DANH SÁCH CÁC BẢNG, HÌNH VẼ"),
  subTitle("Danh sách bảng"), new TableOfContents("Danh mục bảng", { hyperlink: true, stylesWithLevels: [new StyleLevel("ChuThichBang", 4)] }),
  subTitle("Danh sách hình vẽ"), new TableOfContents("Danh mục hình", { hyperlink: true, stylesWithLevels: [new StyleLevel("ChuThichHinh", 4)] }),
];

const heading = (id, name, size, extra = {}) => ({
  id, name, basedOn: "Normal", next: "Normal", quickFormat: true,
  run: { font: FONT, size, bold: true, color: "000000", ...(extra.run || {}) },
  paragraph: { spacing: { before: extra.before ?? 240, after: extra.after ?? 120, line: 312, lineRule: LineRuleType.AUTO }, keepNext: true, keepLines: true, alignment: extra.align, outlineLevel: extra.outline, indent: { firstLine: 0 } },
});
const tocStyle = (id, name, indent, bold) => ({
  id, name, basedOn: "Normal", next: "Normal",
  run: { font: FONT, size: BODY, bold },
  paragraph: { spacing: { before: 0, after: 0, line: 312, lineRule: LineRuleType.AUTO }, indent: { left: indent, right: 400, firstLine: 0 }, tabStops: [{ type: TabStopType.RIGHT, position: TEXT_W, leader: "dot" }] },
});

const doc = new Document({
  creator: meta.student.name, title: meta.titleLines.join(" "), description: "Đồ án tốt nghiệp",
  features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: BODY }, paragraph: { spacing: LINE } } },
    paragraphStyles: [
      heading("Heading1", "Heading 1", 28, { align: AlignmentType.CENTER, before: 0, after: 360, outline: 0 }),
      heading("Heading2", "Heading 2", BODY, { before: 240, after: 120, outline: 1 }),
      heading("Heading3", "Heading 3", BODY, { before: 180, after: 60, outline: 2, run: { italics: true } }),
      heading("Heading4", "Heading 4", BODY, { before: 120, after: 0, outline: 3, run: { bold: false, italics: true } }),
      { id: "ChuThichHinh", name: "ChuThichHinh", basedOn: "Normal", next: "Normal", run: { font: FONT, size: CAPTION, italics: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 0, after: 200, line: 300, lineRule: LineRuleType.AUTO } } },
      { id: "ChuThichBang", name: "ChuThichBang", basedOn: "Normal", next: "Normal", run: { font: FONT, size: CAPTION, italics: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 160, after: 80, line: 300, lineRule: LineRuleType.AUTO } } },
      { id: "ChuThichMa", name: "ChuThichMa", basedOn: "Normal", next: "Normal", run: { font: FONT, size: CAPTION, italics: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 160, after: 80, line: 300, lineRule: LineRuleType.AUTO } } },
      { id: "TieuDeRieng", name: "TieuDeRieng", basedOn: "Normal", next: "Normal", run: { font: FONT, size: 28, bold: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 0, after: 360, line: 312, lineRule: LineRuleType.AUTO } } },
      tocStyle("TOC1", "toc 1", 0, true), tocStyle("TOC2", "toc 2", 400, false), tocStyle("TOC3", "toc 3", 800, false), tocStyle("TOC4", "toc 4", 0, false),
      tocStyle("TableofFigures", "table of figures", 0, false),
    ],
  },
  numbering: {
    config: [
      { reference: "bullet", levels: [0, 1, 2].map((lv) => ({ level: lv, format: LevelFormat.BULLET, text: ["–", "+", "•"][lv], alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: CM * (1.3 + lv * 0.7), hanging: 360 } } } })) },
      { reference: "num", levels: [0, 1, 2].map((lv) => ({ level: lv, format: [LevelFormat.DECIMAL, LevelFormat.LOWER_LETTER, LevelFormat.LOWER_ROMAN][lv], text: ["%1.", "%2)", "%3."][lv], alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: CM * (1.3 + lv * 0.7), hanging: 400 } } } })) },
    ],
  },
  sections: [
    { properties: { page: { size: PAGE, margin: { ...MARGIN, top: 1000, footer: 900 }, borders: frame() } }, footers: { default: coverFooter() }, children: coverPage(false) },
    { properties: { type: SectionType.NEXT_PAGE, page: { size: PAGE, margin: { ...MARGIN, top: 1000, footer: 900 }, borders: frame() } }, footers: { default: coverFooter() }, children: coverPage(true) },
    { properties: { type: SectionType.NEXT_PAGE, page: { size: PAGE, margin: MARGIN } },
      footers: { default: new Footer({ children: [new Paragraph({ children: [] })] }) },
      children: [...remarkPage("HƯỚNG DẪN"), ...remarkPage("PHẢN BIỆN"), ...summary, ...assignmentPage()] },
    { properties: { type: SectionType.NEXT_PAGE, page: { size: PAGE, margin: MARGIN, pageNumbers: { start: 1, formatType: NumberFormat.LOWER_ROMAN } } },
      footers: { default: footer() },
      children: [...front, ...tocBlock, ...lists, ...symbolsAndAbbreviations()] },
    { properties: { type: SectionType.ODD_PAGE, page: { size: PAGE, margin: MARGIN, pageNumbers: { start: 1, formatType: NumberFormat.DECIMAL } } },
      footers: { default: footer() },
      children: [...main, ...references(), ...appendix] },
  ],
});

// Cover and spine for the print shop: the strip on the left of the form's picture (name, title, year, read from top to bottom).
const spineCell = (text, height, align) => new TableRow({ height: { value: height, rule: HeightRule.EXACT }, children: [new TableCell({ width: { size: 900, type: WidthType.DXA }, verticalAlign: VerticalAlign.CENTER,
  textDirection: TextDirection.TOP_TO_BOTTOM_RIGHT_TO_LEFT, borders: { ...NO_BORDERS, left: THIN, right: THIN }, children: text.split("\n").map((line) => new Paragraph({ alignment: align, spacing: single, children: [T(line, 12)] })) })] });
const spine = new Document({ creator: meta.student.name, title: "Gáy đồ án", styles: { default: { document: { run: { font: FONT, size: BODY } } } }, sections: [{
  properties: { page: { size: PAGE, margin: { top: 900, bottom: 700, left: 5500, right: 1000 } } },
  children: [new Table({ width: { size: 900, type: WidthType.DXA }, columnWidths: [900], layout: TableLayoutType.FIXED, rows: [
    spineCell(meta.student.name, 3000, AlignmentType.CENTER), spineCell([meta.coverTitleLines.slice(0, 2), meta.coverTitleLines.slice(2)].map((half) => half.join(" ")).join("\n").toLocaleUpperCase("vi"), 10300, AlignmentType.CENTER), spineCell(String(meta.year), 1500, AlignmentType.CENTER)] })] }] });

Packer.toBuffer(spine).then((buf) => fs.writeFileSync(path.join(BUILD, `${FILE.replace("_Baocao_", "_GayBia_")}.docx`), buf));
Packer.toBuffer(doc).then((buf) => {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, buf);
  console.log(`wrote ${OUT} (${(buf.length / 1024).toFixed(0)} KB), ${citeOrder.length} references cited, ${Object.keys(labels).length} labels`);
});
