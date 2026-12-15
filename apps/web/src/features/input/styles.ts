// Shared look of the photo and voice question tools under the chat composer: small pill buttons, and a card that
// opens only while a photo or a recording is being checked.
export const INPUT_TOOL_BUTTON =
  "inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium " +
  "text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900 disabled:cursor-not-allowed disabled:opacity-60 " +
  "dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white";

export const INPUT_TOOL_PRIMARY =
  "campus-input-primary inline-flex items-center rounded-full bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white transition-colors " +
  "hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50";

export const INPUT_TOOL_PANEL =
  "space-y-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm dark:border-slate-700 dark:bg-slate-900";

export const INPUT_TOOL_FIELD =
  "mt-1 block w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-normal text-slate-900 " +
  "focus:outline-none focus:ring-2 focus:ring-blue-500 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100";

// Icon-only trigger drawn inside the chat composer bar (compact mode). The name stays for screen readers and on hover.
export const INPUT_TOOL_ICON =
  "campus-input-icon inline-flex h-10 w-10 shrink-0 cursor-pointer items-center justify-center rounded-full text-slate-500 " +
  "transition-colors hover:bg-slate-100 hover:text-slate-900 focus-within:ring-2 focus-within:ring-blue-500 " +
  "disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-white";
