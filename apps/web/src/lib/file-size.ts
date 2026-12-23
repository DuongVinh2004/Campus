/** "850 byte", "420 KB", "1,4 MB". */
export const fileSize = (bytes: number): string =>
  bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1).replace(".", ",")} MB` : bytes >= 1024 ? `${Math.round(bytes / 1024)} KB` : `${bytes} byte`;
