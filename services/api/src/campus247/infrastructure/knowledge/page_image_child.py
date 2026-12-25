"""Draws one page of a PDF as a WebP picture on standard output. page_images.py starts it as a process of its own, with limits: the file came from outside."""
import io
import sys

NO_SUCH_PAGE = 3


def main(path: str, number: int, width: int, height: int) -> int:
    import pypdfium2  # what pdfplumber draws with; loading pdfplumber itself would double the time

    document = pypdfium2.PdfDocument(path)
    if not 1 <= number <= len(document):
        return NO_SUCH_PAGE
    page = document[number - 1]
    across, down = page.get_size()
    picture = page.render(scale=min(width / across, height / down)).to_pil().convert("RGB")
    out = io.BytesIO()
    picture.save(out, "WEBP", quality=80)
    sys.stdout.buffer.write(out.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], *map(int, sys.argv[2:5])))
