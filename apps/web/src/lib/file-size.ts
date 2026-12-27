const short = (n: number) => n.toFixed(1).replace(/\.0$/, "").replace(".", ",");
/** "850 byte", "420 KB", "1,4 MB", "5 MB". */
export const fileSize = (bytes: number): string =>
  bytes >= 1073741824 ? `${short(bytes / 1073741824)} GB` : bytes >= 1048576 ? `${short(bytes / 1048576)} MB` : bytes >= 1024 ? `${Math.round(bytes / 1024)} KB` : `${bytes} byte`;
