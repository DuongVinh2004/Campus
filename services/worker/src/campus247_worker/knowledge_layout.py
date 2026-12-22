"""Generic native PDF layout, table cells and review previews; no semantic inference."""
from __future__ import annotations

import io
import time


def image_coverage(images, width, height):
    """Share of the page covered by raster images, 0..1. A scan is often cut into strips, so areas are added up."""
    total = 0.0
    for image in images:
        x0, y0, x1, y1 = image["bbox"]
        total += max(0.0, min(x1, width) - max(x0, 0.0)) * max(0.0, min(y1, height) - max(y0, 0.0))
    return round(min(1.0, total / (width * height)), 4) if width > 0 and height > 0 else 0.0


MOST_SHAPES = 10_000       # lines and curves of one page: a map or a drawing exported from CAD has more, and they say nothing about the text


def enrich(raw, result, *, seconds=float("inf")):
    """Adds `layout` to every page reached in the given time. A page of a large table takes seconds, and a document of hundreds of them
    is worth more with its text alone than not at all."""
    end = time.monotonic() + seconds
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTImage, LTLine, LTRect, LTCurve, LTContainer
    # Use the same native PDFMiner engine as the retained pipeline, without
    # importing a rendering library into the read-only/no-socket parser.
    drawn_pages = extract_pages(io.BytesIO(raw))
    for output in result["pages"]:
        if time.monotonic() > end:
            break
        page = next(drawn_pages)
        chars, images, lines, rectangles, curves, shapes, drawn = [], [], [], [], [], [], 0
        def visit(item):
            nonlocal drawn
            box = [float(item.x0), float(page.height-item.y1), float(item.x1), float(page.height-item.y0)] if hasattr(item, "bbox") else None
            if isinstance(item, LTChar):
                chars.append({"bbox": box, "text": item.get_text()})
            elif isinstance(item, LTImage):
                images.append({"bbox": box, "name": item.name})
            elif isinstance(item, (LTLine, LTRect, LTCurve)) and drawn >= MOST_SHAPES:
                drawn += 1
                if not isinstance(item, (LTLine, LTRect)):
                    curves.append(None)
                return
            elif isinstance(item, LTLine):
                lines.append(box)
            elif isinstance(item, LTRect):
                rectangles.append(box)
                x0, y0, x1, y1 = box
                lines.extend(([x0,y0,x1,y0], [x0,y1,x1,y1], [x0,y0,x0,y1], [x1,y0,x1,y1]))
            elif isinstance(item, LTCurve):
                curves.append(box)
            if isinstance(item, (LTLine, LTRect, LTCurve)):
                drawn += 1
                shapes.append({"object_index": len(shapes), "kind": type(item).__name__, "bbox": box,
                    "points": [[float(x), float(page.height-y)] for x,y in item.pts]})
            if isinstance(item, LTContainer):
                for child in item:
                    visit(child)
        visit(page)
        if drawn > MOST_SHAPES:
            lines, shapes = [], []  # a part of them would be a wrong table; the text and the pictures of the page stay
        from campus247_worker.knowledge_table_layout import closed_grid_cells
        cells, grid_issues = closed_grid_cells(lines, chars)
        tables = [{"cells": cells, "method": "closed-axis-regions-v2", "semantics_verified": False}] if len(cells)>=4 else []
        result["issues"].extend({**issue, "page": output["page"]} for issue in grid_issues)
        output["image_coverage"] = image_coverage(images, page.width, page.height)
        if images:
            route, reason = "RASTER_OR_MIXED", "RASTER_COVERAGE_REQUIRES_REVIEW"
        elif tables:
            route, reason = "NATIVE_TABLE", "TABLE_CONDITIONS_REQUIRES_REVIEW"
        elif drawn:
            route, reason = "NATIVE_GRAPHICS", "GRAPHIC_RELATIONS_REQUIRES_REVIEW"
        else:
            route, reason = "NATIVE_TEXT", None
        output["layout"] = {"route": route, "width": page.width, "height": page.height,
            "coordinate_system": "PDF points; x from left, y from top", "rotation": page.rotate,
            "tables": tables, "images": images, "lines": lines, "curve_count": len(curves),
            "shapes": shapes, "shape_count": drawn,
            "rectangle_count": len(rectangles), "semantics_verified": False, "ocr_applied": False}
        if reason:
            result["issues"].append({"page": output["page"], "code": reason,
                "fields": ["coverage", "units", "conditions", "relationships"]})
        if reason or any(issue["page"] == output["page"] for issue in result["issues"]):
            output["preview_status"] = "PENDING_RENDER"
    else:
        if next(drawn_pages, None) is not None:
            raise ValueError("Page count differs between the two readers")
    return result
