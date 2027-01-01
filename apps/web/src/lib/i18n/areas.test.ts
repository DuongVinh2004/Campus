import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { chatVi } from "./chat";
import { en } from "./en";
import { learningVi } from "./learning";
import { recordsVi } from "./records";
import { vi } from "./vi";

const SRC = path.resolve(__dirname, "../..");
const AREAS = { learning: learningVi, records: recordsVi, chat: chatVi };

function sources(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap(entry => {
    const file = path.join(folder, entry.name);
    if (entry.isDirectory()) return entry.name === "i18n" ? [] : sources(file);
    return /\.tsx?$/.test(entry.name) && !/\.test\./.test(entry.name) ? [file] : [];
  });
}

describe("text kept with the part of the site that shows it", () => {
  const files = sources(SRC).map(file => ({ name: path.relative(SRC, file).split(path.sep).join("/"), text: readFileSync(file, "utf8") }));

  it.each(Object.entries(AREAS))("every file that names a text of %s brings that text with it", (area, texts) => {
    const keys = new Set(Object.keys(texts));
    const without = files.filter(({ text }) => !text.includes(`@/lib/i18n/${area}"`)
      && [...text.matchAll(/["'`]([A-Za-z0-9]+(?:\.[A-Za-z0-9_]+)+)["'`]/g)].some(([, key]) => keys.has(key)));
    expect(without.map(file => file.name)).toEqual([]);
  });

  it("a key built from parts belongs to a file that brings the area of every key it can become", () => {
    const missing = files.flatMap(({ name, text }) => [...text.matchAll(/`([A-Za-z0-9]+\.[A-Za-z0-9_.]*)\$\{/g)].flatMap(([, start]) =>
      Object.entries(AREAS).filter(([area, texts]) => Object.keys(texts).some(key => key.startsWith(start)) && !text.includes(`@/lib/i18n/${area}"`))
        .map(([area]) => `${name}: ${start} (${area})`)));
    expect(missing).toEqual([]);
  });

  it("no key is in two places, and English has them all", () => {
    const areas = Object.values(AREAS).flatMap(texts => Object.keys(texts));
    expect(new Set(areas).size).toBe(areas.length);
    expect(Object.keys(vi).sort()).toEqual(Object.keys(en).sort());
  });
});
