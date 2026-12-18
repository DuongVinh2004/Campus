// Build the graduation thesis (.docx) from docs/thesis/src/*.md.
// Run: node docs/thesis/tools/build_docx.cjs   (needs NODE_PATH pointing at a node_modules that has `docx`)
// Markdown dialect (block level):
//   # CHƯƠNG 3. TITLE            chapter (new page, numbering scope for figures/tables/equations)
//   # LỜI CẢM ƠN {.front}         unnumbered front-matter title (in the table of contents)
//   ## 3.1 Title / ### 3.1.1 / #### Title   section levels (numbers are written by hand)
//   ![Caption](figures/x.png){#fig:label w=14}   figure, caption below, w in cm
//   Bảng: Caption {#tbl:label widths=20,40,40}    caption line directly above a pipe table
//   $$ latex $$ {#eq:label}                      display equation, numbered (n.m)
//   ```lang ... ```                               code block (optional caption line "Mã: Caption" above)
//   - item / 1. item                              lists (two-space indent = nested)
//   > text                                        indented note paragraph (no first-line indent)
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
} = D;

const ROOT = path.resolve(__dirname, "..");
const SRC = path.join(ROOT, "src");
const BUILD = path.join(ROOT, "build");
const OUT = process.argv[2] || path.join(ROOT, "build", "BaoCao_DATN_DuongXuanVinh.docx");
const PY = process.env.THESIS_PY || "E:/thesis-tools/venv/Scripts/python.exe";
fs.mkdirSync(path.join(BUILD, "eq"), { recursive: true });

// ---------- page geometry (A4, margins as the 06/2026 HUCE reference thesis) ----------
const CM = 567; // twips per cm
const PAGE = { width: 11906, height: 16838 };
const MARGIN = { top: 1440, bottom: 1440, left: 1440, right: 1440, header: 708, footer: 567 };
const TEXT_W = PAGE.width - MARGIN.left - MARGIN.right; // 9026 dxa
const PX_PER_CM = 96 / 2.54;
const FONT = "Times New Roman";
const BODY = 24; // half-points = 12 pt
const LINE = { line: 360, lineRule: LineRuleType.AUTO }; // 1.5 lines

const meta = JSON.parse(fs.readFileSync(path.join(SRC, "meta.json"), "utf8"));
const refs = JSON.parse(fs.readFileSync(path.join(SRC, "refs.json"), "utf8"));

// ---------- load sources ----------
const order = meta.files;
const docs = order.map((f) => ({ file: f, lines: fs.readFileSync(path.join(SRC, f), "utf8").replace(/\r\n/g, "\n").split("\n") }));

// ---------- pass 1: numbering of figures, tables, equations; citation order ----------
const labels = {}; // label -> "3.1"
const citeOrder = [];
function chapterKey(line) {
  let m = line.match(/^#\s+CHƯƠNG\s+(\d+)/i);
  if (m) return m[1];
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
function runs(text, base = {}) {
  const out = [];
  // tokens: **b**, *i*, `c`, [@cite], @fig:x refs, [text](url)
  const re = /(\$[^$\s][^$]*\$|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[@[^\]]+\]|@(?:fig|tbl|eq):[\w-]+|\[[^\]]+\]\([^)]+\))/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("$")) out.push(...mathRuns(t.slice(1, -1), base));
    else if (t.startsWith("**")) out.push(...runs(t.slice(2, -2), { ...base, bold: true }));
    else if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), ...base, font: "Consolas", size: Math.round((base.size || BODY) * 0.9) }));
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
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}

// ---------- block builders ----------
const body = (text, opts = {}) => new Paragraph({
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
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 }, keepNext: true, children: [new ImageRun({ type: ext, data: buf, transformation: { width: Math.round(wpx), height: Math.round(hpx) } })] }),
    new Paragraph({ style: "ChuThichHinh", children: runs(`Hình ${chapNo}.${idx}: ${caption}`) }),
  ];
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
  const mkCell = (text, i, head) => new TableCell({
    width: { size: cw[i], type: WidthType.DXA }, borders, verticalAlign: VerticalAlign.CENTER,
    shading: head ? { fill: "E7E6E6", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 40, bottom: 40, left: 90, right: 90 },
    children: text.split("<br>").map((part) => new Paragraph({
      alignment: head ? AlignmentType.CENTER : t.aligns[i] === "c" ? AlignmentType.CENTER : t.aligns[i] === "r" ? AlignmentType.RIGHT : AlignmentType.LEFT,
      spacing: { line: 264, lineRule: LineRuleType.AUTO, before: 0, after: 0 },
      children: runs(part, { size: 22, bold: head || undefined }),
    })),
  });
  return new Table({
    width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: cw, layout: TableLayoutType.FIXED,
    rows: [
      new TableRow({ tableHeader: true, cantSplit: true, children: t.header.map((h, i) => mkCell(h, i, true)) }),
      ...t.body.map((r) => new TableRow({ cantSplit: true, children: t.header.map((_, i) => mkCell(r[i] || "", i, false)) })),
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
    children: [new TextRun({ children: [new D.Tab()] }), new ImageRun({ type: "png", data: buf, transformation: { width: Math.round(w * scale), height: Math.round(h * scale) } }), new TextRun({ children: [new D.Tab(), `(${chapNo}.${idx})`] })],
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
  return new Paragraph({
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
      let title = m[2].replace(/\s*\{\.front\}\s*$/, "");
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
function coverPage(withSupervisor) {
  const p = [];
  p.push(centered([T("BỘ GIÁO DỤC VÀ ĐÀO TẠO", 14)]));
  p.push(centered([T("TRƯỜNG ĐẠI HỌC XÂY DỰNG HÀ NỘI", 14)]));
  p.push(centered([T("----------", 12)], { after: 1200 }));
  p.push(centered([T(meta.student.name.toUpperCase(), 18)], { after: 600 }));
  for (const l of meta.titleLines) p.push(centered([T(l, 16)]));
  p.push(centered([T("ĐỒ ÁN TỐT NGHIỆP", 18)], { before: 600 }));
  p.push(centered([T("Ngành Công nghệ thông tin", 15)]));
  p.push(centered([T("Chuyên ngành Công nghệ phần mềm", 15)], { after: withSupervisor ? 480 : 2400 }));
  if (withSupervisor) {
    const row = (k, v) => new Paragraph({ spacing: { ...LINE }, indent: { left: 2 * CM }, tabStops: [{ type: TabStopType.LEFT, position: 7 * CM }], children: [T(k, 13, false), T("\t" + v, 13, true)] });
    p.push(row("Giảng viên hướng dẫn:", meta.supervisor));
    p.push(row("Sinh viên thực hiện:", meta.student.name));
    p.push(row("Mã số sinh viên:", meta.student.id));
    p.push(row("Lớp:", meta.student.class));
    p.push(new Paragraph({ spacing: { after: 1200 }, children: [] }));
  }
  p.push(centered([T(meta.placeDate, 14)]));
  return p;
}

function assignmentPage() {
  const p = [];
  p.push(listTitle("PHIẾU GIAO NHIỆM VỤ ĐỒ ÁN TỐT NGHIỆP", false));
  const line = (label, value) => new Paragraph({ spacing: { ...LINE }, children: [T(label, 12, true), T(value ? " " + value : "", 12, false)] });
  const dots = () => new Paragraph({ spacing: { ...LINE }, tabStops: [{ type: TabStopType.RIGHT, position: TEXT_W, leader: "dot" }], children: [new TextRun("\t")] });
  p.push(line("1. Thông tin về sinh viên"));
  p.push(new Paragraph({ spacing: { ...LINE }, children: [T(`Họ và tên sinh viên: ${meta.student.name}`, 12, false)] }));
  p.push(new Paragraph({ spacing: { ...LINE }, children: [T(`Mã số sinh viên: ${meta.student.id}        Lớp: ${meta.student.class}        Khóa: ${meta.student.cohort}`, 12, false)] }));
  p.push(new Paragraph({ spacing: { ...LINE }, children: [T(`Giảng viên hướng dẫn: ${meta.supervisor}`, 12, false)] }));
  p.push(new Paragraph({ spacing: { ...LINE }, children: [T(`Tên đề tài: ${meta.titleLines.join(" ")}`, 12, false)] }));
  p.push(line("2. Mục đích, nội dung của đồ án tốt nghiệp"));
  for (let i = 0; i < 4; i++) p.push(dots());
  p.push(line("3. Các nhiệm vụ cụ thể của đồ án tốt nghiệp"));
  for (let i = 0; i < 5; i++) p.push(dots());
  p.push(line("4. Lời cam đoan của sinh viên"));
  p.push(body("Tôi cam đoan nội dung đồ án tốt nghiệp này do tôi thực hiện dưới sự hướng dẫn của giảng viên hướng dẫn. Các kết quả nêu trong đồ án là trung thực, không sao chép toàn văn của bất kỳ công trình nào khác.", { noIndent: true }));
  p.push(new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { ...LINE }, children: [T("Hà Nội, ngày ..... tháng ..... năm 20.....", 12, false, { italics: true })] }));
  p.push(new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { ...LINE, after: 900 }, indent: { right: CM }, children: [T("Sinh viên (ký và ghi rõ họ tên)", 12, false)] }));
  p.push(line("5. Xác nhận của giảng viên hướng dẫn về mức độ hoàn thành đồ án và cho phép bảo vệ"));
  for (let i = 0; i < 3; i++) p.push(dots());
  p.push(new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { ...LINE }, children: [T("Hà Nội, ngày ..... tháng ..... năm 20.....", 12, false, { italics: true })] }));
  p.push(new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { ...LINE }, indent: { right: CM }, children: [T("Giảng viên hướng dẫn (ký và ghi rõ họ tên)", 12, false)] }));
  return p;
}

function listTitle(text, inToc = true) {
  // Titles left out of the table of contents (the contents page itself, the assignment form) use a look-alike style.
  return inToc ? new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun(text)] })
    : new Paragraph({ style: "TieuDeRieng", pageBreakBefore: true, children: [new TextRun(text)] });
}

function abbreviations() {
  const rows = fs.readFileSync(path.join(SRC, "abbreviations.tsv"), "utf8").replace(/\r/g, "").split("\n").filter((l) => l.trim() && !l.startsWith("#")).map((l) => l.split("\t"));
  rows.sort((a, b) => a[0].localeCompare(b[0], "vi"));
  const t = { header: ["Từ viết tắt", "Tên đầy đủ (tiếng Anh)", "Ý nghĩa"], aligns: ["l", "l", "l"], body: rows };
  return [listTitle("DANH MỤC TỪ VIẾT TẮT"), table(t, "widths=18,42,40")];
}

function references() {
  const out = [new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("TÀI LIỆU THAM KHẢO")] })];
  const unused = Object.keys(refs).filter((k) => !citeNo[k]);
  if (unused.length) console.warn("references never cited:", unused.join(", "));
  for (const key of citeOrder) {
    out.push(new Paragraph({
      alignment: AlignmentType.JUSTIFIED, spacing: { line: 312, lineRule: LineRuleType.AUTO, after: 80 },
      indent: { left: 680, hanging: 680 }, tabStops: [{ type: TabStopType.LEFT, position: 680 }],
      children: [new TextRun(`[${citeNo[key]}]\t`), ...runs(refs[key])],
    }));
  }
  return out;
}

// ---------- assemble ----------
const footer = (fmt) => new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], size: BODY })] })] });
// file name prefix: 0x = front matter, 1x-8x = chapters, 9x = appendices (after the references)
const front = [], main = [], appendix = [];
for (const d of docs) {
  const target = d.file.startsWith("0") ? front : d.file.startsWith("9") ? appendix : main;
  target.push(...convert(d.lines));
}
const tocBlock = [
  listTitle("MỤC LỤC", false),
  new TableOfContents("Mục lục", { hyperlink: true, headingStyleRange: "1-3" }),
];
const figList = [listTitle("DANH MỤC HÌNH VẼ"), new TableOfContents("Danh mục hình", { hyperlink: true, stylesWithLevels: [new StyleLevel("ChuThichHinh", 1)] })];
const tblList = [listTitle("DANH MỤC BẢNG BIỂU"), new TableOfContents("Danh mục bảng", { hyperlink: true, stylesWithLevels: [new StyleLevel("ChuThichBang", 1)] })];

const heading = (id, name, size, extra = {}) => ({
  id, name, basedOn: "Normal", next: "Normal", quickFormat: true,
  run: { font: FONT, size, bold: true, color: "000000", ...(extra.run || {}) },
  paragraph: { spacing: { before: extra.before ?? 240, after: extra.after ?? 120, line: 360, lineRule: LineRuleType.AUTO }, keepNext: true, keepLines: true, alignment: extra.align, outlineLevel: extra.outline, indent: { firstLine: 0 } },
});
const tocStyle = (id, name, indent, bold) => ({
  id, name, basedOn: "Normal", next: "Normal",
  run: { font: FONT, size: BODY, bold },
  paragraph: { spacing: { before: 0, after: 0, line: 312, lineRule: LineRuleType.AUTO }, indent: { left: indent, firstLine: 0 }, tabStops: [{ type: TabStopType.RIGHT, position: TEXT_W, leader: "dot" }] },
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
      { id: "ChuThichHinh", name: "ChuThichHinh", basedOn: "Normal", next: "Normal", run: { font: FONT, size: BODY, italics: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 0, after: 200, line: 300, lineRule: LineRuleType.AUTO } } },
      { id: "ChuThichBang", name: "ChuThichBang", basedOn: "Normal", next: "Normal", run: { font: FONT, size: BODY, italics: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 160, after: 80, line: 300, lineRule: LineRuleType.AUTO } } },
      { id: "ChuThichMa", name: "ChuThichMa", basedOn: "Normal", next: "Normal", run: { font: FONT, size: BODY, italics: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 160, after: 80, line: 300, lineRule: LineRuleType.AUTO } } },
      { id: "TieuDeRieng", name: "TieuDeRieng", basedOn: "Normal", next: "Normal", run: { font: FONT, size: 28, bold: true }, paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 0, after: 360, line: 360, lineRule: LineRuleType.AUTO } } },
      tocStyle("TOC1", "toc 1", 0, true), tocStyle("TOC2", "toc 2", 400, false), tocStyle("TOC3", "toc 3", 800, false),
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
    { properties: { page: { size: PAGE, margin: MARGIN } }, children: [...coverPage(false)] },
    { properties: { type: SectionType.NEXT_PAGE, page: { size: PAGE, margin: MARGIN } }, children: [...coverPage(true)] },
    { properties: { type: SectionType.NEXT_PAGE, page: { size: PAGE, margin: MARGIN, pageNumbers: { start: 1, formatType: NumberFormat.LOWER_ROMAN } } },
      footers: { default: footer() },
      children: [...assignmentPage().slice(0), ...front, ...tocBlock, ...abbreviations(), ...figList, ...tblList] },
    { properties: { type: SectionType.NEXT_PAGE, page: { size: PAGE, margin: MARGIN, pageNumbers: { start: 1, formatType: NumberFormat.DECIMAL } } },
      footers: { default: footer() },
      children: [...main, ...references(), ...appendix] },
  ],
});

Packer.toBuffer(doc).then((buf) => {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, buf);
  console.log(`wrote ${OUT} (${(buf.length / 1024).toFixed(0)} KB), ${citeOrder.length} references cited, ${Object.keys(labels).length} labels`);
});
