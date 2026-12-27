// Which parts to run: pieces of their names with "|" between them ("CG-38|CG-39"), or nothing for all of them.
export const pick = (text) => text && { test: (name) => text.split("|").some((piece) => name.includes(piece)) };
