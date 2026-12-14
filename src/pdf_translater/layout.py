from enum import StrEnum
from pathlib import Path

import pymupdf as pdf

from .cancel import Cancellation


class Layout(StrEnum):
    SIDE_BY_SIDE = "side-by-side"
    TWO_ROWS = "two-rows"
    ALTERNATING = "alternating"
    CHINESE = "chinese"


def open_pdf(path: Path) -> pdf.Document:
    try:
        document = pdf.open(path, filetype="pdf")
    except (RuntimeError, ValueError) as exc:
        raise ValueError(f"无法打开 PDF 文件：{path.name}") from exc
    if document.needs_pass or not document.page_count:
        document.close()
        raise ValueError(f"请提供已解密且含有页面的 PDF 文件：{path.name}")
    return document


def validate_part(path: Path, expected_pages: int) -> None:
    with open_pdf(path) as document:
        if document.page_count != expected_pages:
            raise ValueError(
                f"译文页数为 {document.page_count}，预期为 {expected_pages}。"
            )


def _place(canvas, doc, index: int, cell) -> None:
    page = doc[index]
    if not page.get_contents():
        return
    rotation = page.rotation
    # Use an unrotated source box for the form, then apply the display rotation.
    if rotation:
        page.set_rotation(0)
    try:
        canvas.show_pdf_page(cell, doc, index, rotate=-rotation)
    finally:
        if rotation:
            page.set_rotation(rotation)


def compose(
    source: pdf.Document,
    first: int,
    parts: list[Path],
    output: Path,
    mode: Layout,
    *,
    cancel: Cancellation | None = None,
) -> None:
    """Use PDF page objects so text, vector graphics and images remain intact."""
    cancel = cancel or Cancellation()
    with pdf.open() as translated, pdf.open() as result:
        for path in parts:
            cancel.check()
            with open_pdf(path) as part:
                translated.insert_pdf(part)

        page_count = translated.page_count
        if mode == Layout.CHINESE:
            result.insert_pdf(translated)
        elif mode == Layout.ALTERNATING:
            for index in range(page_count):
                cancel.check()
                result.insert_pdf(
                    source, from_page=first + index, to_page=first + index
                )
                result.insert_pdf(translated, from_page=index, to_page=index)
        else:
            rows_per_page = 2 if mode == Layout.TWO_ROWS else 1
            for index in range(0, page_count, rows_per_page):
                cancel.check()
                sizes = []
                for row_index in range(index, min(index + rows_per_page, page_count)):
                    left = source[first + row_index].rect
                    right = translated[row_index].rect
                    sizes.append(
                        (max(left.width, right.width), max(left.height, right.height))
                    )
                # Keep the last sheet at two rows if the source has an odd page count.
                heights = [height for _, height in sizes]
                if len(heights) < rows_per_page:
                    heights.append(heights[-1])
                cell_width = max(width for width, _ in sizes)
                canvas = result.new_page(width=2 * cell_width, height=sum(heights))
                top = 0.0
                for row, height in enumerate(heights[: len(sizes)]):
                    _place(
                        canvas,
                        source,
                        first + index + row,
                        pdf.Rect(0, top, cell_width, top + height),
                    )
                    _place(
                        canvas,
                        translated,
                        index + row,
                        pdf.Rect(cell_width, top, 2 * cell_width, top + height),
                    )
                    top += height

        result.set_metadata(
            {
                key: value
                for key, value in source.metadata.items()
                if key not in {"format", "encryption"} and value
            }
        )
        outline = []
        for level, title, source_page in source.get_toc():
            index = source_page - 1 - first
            if 0 <= index < page_count:
                out_index = {
                    Layout.CHINESE: index,
                    Layout.ALTERNATING: index * 2,
                    Layout.SIDE_BY_SIDE: index,
                    Layout.TWO_ROWS: index // 2,
                }[mode]
                level = min(level, outline[-1][0] + 1 if outline else 1)
                outline.append([level, title, out_index + 1])
        if outline:
            result.set_toc(outline)
        cancel.check()
        result.save(output, garbage=3, deflate=True)
