import { existsSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// What a page imports statically is sent before the page works. On a phone with a weak signal these modules cost seconds, and
// one import line is enough to bring them back to every page, so the import graph itself is checked.
const SRC = path.resolve(__dirname, "..");
const HEAVY = {
  sampleData: "lib/data/mock/fixtures.ts",
  english: "lib/i18n/en.ts",
  markdown: "features/chat/ChatMarkdown.tsx",
  sourcesWorkspace: "features/knowledge/KnowledgePlatform.tsx",
  demoCases: "features/documents/CertificateWorkspace.tsx",
  pdfViewer: "features/learning/reader/LearningPdfReader.tsx",
  tutor: "features/learning/LectureTutor.tsx",
};

function resolve(from: string, specifier: string): string | null {
  const base = specifier.startsWith("@/") ? path.join(SRC, specifier.slice(2))
    : specifier.startsWith(".") ? path.resolve(path.dirname(from), specifier) : null;
  if (!base) return null;
  return [base, `${base}.ts`, `${base}.tsx`, path.join(base, "index.ts"), path.join(base, "index.tsx")]
    .find(file => existsSync(file) && statSync(file).isFile()) ?? null;
}

function staticImports(entry: string): Set<string> {
  const seen = new Set<string>();
  const queue = [path.join(SRC, entry)];
  while (queue.length) {
    const file = queue.pop()!;
    if (seen.has(file) || !/\.tsx?$/.test(file)) continue;
    seen.add(file);
    for (const match of readFileSync(file, "utf8").matchAll(/(?:^|\n)\s*(?:import|export)\s+(type\s)?[^;"']*?from\s*["']([^"']+)["']/g)) {
      const target = match[1] ? null : resolve(file, match[2]);
      if (target) queue.push(target);
    }
  }
  return new Set([...seen].map(file => path.relative(SRC, file).split(path.sep).join("/")));
}

const heavyIn = (entry: string) => {
  const files = staticImports(entry);
  return Object.entries(HEAVY).filter(([, file]) => files.has(file)).map(([name]) => name);
};

describe("what a page sends before it works", () => {
  it("names modules that exist", () => {
    for (const file of Object.values(HEAVY)) expect(existsSync(path.join(SRC, file)), file).toBe(true);
    expect(heavyIn("lib/store.tsx")).toContain("sampleData"); // the walk does find them where they are used
  });

  it.each([
    "app/layout.tsx", "components/shells/PlatformShell.tsx", "components/AppShell.tsx", "features/home/TodayHome.tsx",
    "features/documents/OperationalServiceWorkspace.tsx", "app/login/page.tsx", "app/schedule/page.tsx", "app/rooms/page.tsx",
    "app/tickets/page.tsx", "app/staff/page.tsx", "app/classes/page.tsx", "app/grades/page.tsx", "app/account/page.tsx", "app/privacy/page.tsx", "app/learning/page.tsx", "app/notifications/page.tsx",
  ])("%s brings none of the heavy modules", entry => {
    expect(heavyIn(entry)).toEqual([]);
  });

  it("the assistant's page is drawn before the Markdown its answers need", () => {
    expect(heavyIn("app/chat/page.tsx")).toEqual([]);
  });

  it("a page of the records brings its own view and not those of the other roles", () => {
    const views = ["Advising", "BoardWeek", "ClassesHome", "ExamsHome", "GradeApprovals", "ProgrammeView", "StudentRecords", "TranscriptView"];
    const own = { grades: "TranscriptView", programme: "ProgrammeView", classes: "ClassesHome", exams: "ExamsHome", overview: "BoardWeek" };
    for (const [page, view] of Object.entries(own)) {
      const files = staticImports(`app/${page}/page.tsx`);
      expect(views.filter(name => files.has(`features/records/${name}.tsx`)), page).toEqual([view]);
    }
  });
});
