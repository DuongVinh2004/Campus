/** Whether the file starts the way a PDF (or, for .pptx, a zip) does. A file that cannot be read here is left to the server. */
export function hasLectureContent(file: File): Promise<boolean> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onerror = () => resolve(true);
    reader.onload = () => {
      const head = new TextDecoder("latin1").decode(reader.result as ArrayBuffer);
      resolve(/\.pptx$/i.test(file.name) ? head.startsWith("PK") : head.includes("%PDF-"));
    };
    reader.readAsArrayBuffer(file.slice(0, 1024));
  });
}
