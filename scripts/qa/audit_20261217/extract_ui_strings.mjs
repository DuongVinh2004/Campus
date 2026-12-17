// Extracts every user-visible string candidate from apps/web/src (non-test .ts/.tsx) with the TypeScript compiler:
// JSX text, JSX attribute strings (aria-label, title, placeholder, alt...), string and template literals.
// Output: JSON lines {file, line, kind, attr, text} on stdout. Usage: node extract_ui_strings.mjs > strings.jsonl
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
const require = createRequire(path.join(repo, "apps/web/package.json"));
const ts = require("typescript");
const srcRoot = path.join(repo, "apps/web/src");

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) { if (entry.name !== "__tests__" && entry.name !== "node_modules") walk(p, out); }
    else if (/\.(tsx?|mts)$/.test(entry.name) && !/\.(test|spec)\.tsx?$/.test(entry.name) && !entry.name.endsWith(".d.ts")) out.push(p);
  }
  return out;
}

const files = walk(srcRoot);
let count = 0;
for (const file of files) {
  const text = fs.readFileSync(file, "utf8");
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const rel = path.relative(repo, file).replace(/\\/g, "/");
  const emit = (node, kind, value, attr) => {
    const v = value.replace(/\s+/g, " ").trim();
    if (!v) return;
    const { line } = sf.getLineAndCharacterOfPosition(node.getStart(sf));
    process.stdout.write(JSON.stringify({ file: rel, line: line + 1, kind, attr, text: v }) + "\n");
    count += 1;
  };
  const visit = (node) => {
    if (ts.isJsxText(node)) emit(node, "jsx", node.text);
    else if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      const parent = node.parent;
      // Skip import specifiers, module names and type-level literals.
      if (parent && (ts.isImportDeclaration(parent) || ts.isExportDeclaration(parent) || ts.isLiteralTypeNode(parent) || ts.isExternalModuleReference(parent))) return;
      let attr;
      if (parent && ts.isJsxAttribute(parent)) attr = parent.name.getText(sf);
      else if (parent && ts.isPropertyAssignment(parent)) attr = "prop:" + parent.name.getText(sf);
      emit(node, attr && !attr.startsWith("prop:") ? "attr" : "literal", node.text, attr);
    } else if (ts.isTemplateExpression(node)) {
      const parts = [node.head.text, ...node.templateSpans.map((s) => "{…}" + s.literal.text)];
      emit(node, "template", parts.join(""));
      // Do not descend into spans' literal parts twice, but still visit expressions.
      node.templateSpans.forEach((s) => visit(s.expression));
      return;
    }
    ts.forEachChild(node, visit);
  };
  ts.forEachChild(sf, visit);
}
process.stderr.write(JSON.stringify({ files: files.length, strings: count }) + "\n");
