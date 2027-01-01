// A name as it is stored ("PGS.TS. Hà Quang Hưng", "Đặng Thu Trang — Phòng Đào tạo", "Lê An (mô phỏng)") is more than the person's name.

const TITLE = /^(?:(?:GS|PGS|TSKH|TS|ThS|KS|BS|CN|NCS)\.?)+$/i;

/** The name alone: no degree before it, no unit or remark after it. */
export function plainName(name: string): string {
  const words = name.split(" — ")[0].replace(/\([^)]*\)/g, " ").trim().split(/\s+/).filter(Boolean);
  while (words.length > 1 && TITLE.test(words[0])) words.shift();
  return words.join(" ");
}

/** Up to two letters for the avatar: first and last word of the name, the way Vietnamese names are shortened. */
export function initials(name: string): string {
  const words = plainName(name).split(" ").filter(Boolean);
  if (!words.length) return "?";
  return (words.length === 1 ? words[0].slice(0, 1) : words[0][0] + words[words.length - 1][0]).toLocaleUpperCase("vi");
}
