import { expect, it } from "vitest";
import { hasLectureContent } from "./lecture-file";

it.each([
  ["bai.pdf", "%PDF-1.7 nội dung", true], ["bai.pdf", "chỉ là chữ", false],
  ["bai.pptx", "PK\u0003\u0004", true], ["bai.pptx", "%PDF-1.7", false],
])("%s holding %j is a lecture file: %s", async (name, content, expected) => {
  expect(await hasLectureContent(new File([content], name))).toBe(expected);
});
