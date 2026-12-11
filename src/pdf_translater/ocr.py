import re
import time
from pathlib import Path

import pymupdf as pdf

from .config import translation_client


def _regions(page, words):
    if not words:
        return [page.rect] if page.get_image_info() or page.get_drawings() else []
    regions = []
    for image in page.get_image_info():
        rect = page.rect & pdf.Rect(image['bbox'])
        if rect.get_area() >= 0.01 * page.rect.get_area() and min(image['width'], image['height']) >= 64:
            if not any(rect == other for other in regions):
                regions.append(rect)
    return regions


def _labels(lines):
    """Join consecutive lines from the same label column."""
    groups = []
    for rect, text in sorted(lines, key=lambda line: (line[0].y0, line[0].x0)):
        for index, (bounds, last, parts) in enumerate(groups):
            height = max(last.height, rect.height)
            gap = rect.y0 - last.y1
            if (
                -0.2 * height <= gap <= 0.45 * height
                and abs(rect.x0 - last.x0) <= 0.4 * height
                and min(last.height, rect.height) >= 0.65 * height
            ):
                groups[index] = (bounds | rect, rect, [*parts, text])
                break
        else:
            groups.append((rect, rect, [text]))
    return [(bounds, ' '.join(parts)) for bounds, _, parts in groups]


class ImageOCR:
    def __init__(self, api, qps, target_lang):
        from rapidocr import RapidOCR

        self.client = translation_client(api)
        self.model = api.model
        self.delay = 1 / qps
        self.target_lang = target_lang
        self.cache = {}
        self.recognizer = RapidOCR(params={
            'EngineConfig.onnxruntime.use_cuda': False,
            'EngineConfig.onnxruntime.use_dml': False,
            'EngineConfig.onnxruntime.intra_op_num_threads': 4,
        })

    def close(self):
        self.client.close()

    def translate(self, text):
        if text not in self.cache:
            time.sleep(self.delay)
            target = '中文' if self.target_lang.lower().startswith('zh') else self.target_lang
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{'role': 'user', 'content': f'将以下图中标注翻译成{target}，只输出简短译文：\n{text}'}],
                max_tokens=128,
            )
            content = response.choices[0].message.content or ''
            self.cache[text] = ' '.join(content.split())
        return self.cache[text]

    def apply(self, source: Path, translated: Path, output: Path):
        import numpy as np

        with pdf.open(source) as original, pdf.open(translated) as result:
            for source_page, target_page in zip(original, result, strict=True):
                if source_page.rotation or target_page.rotation or source_page.rect != target_page.rect:
                    continue
                words = [pdf.Rect(word[:4]) for word in source_page.get_text('words')]
                occupied = words + [pdf.Rect(word[:4]) for word in target_page.get_text('words')]
                font = pdf.Font('china-s')
                for region in _regions(source_page, words):
                    pixels = source_page.get_pixmap(dpi=216, clip=region, alpha=False)
                    rgb = np.frombuffer(pixels.samples, dtype=np.uint8).reshape(pixels.height, pixels.width, 3)
                    found = self.recognizer(rgb[:, :, ::-1].copy())
                    if found.boxes is None:
                        continue
                    lines = []
                    for points, label, score in zip(found.boxes, found.txts, found.scores, strict=True):
                        if re.fullmatch(r'[A-Z]{2}', label.strip()):
                            continue
                        if score < 0.78 or not re.search(r'[A-Za-z]{2,}', label) or re.search(r'[\u3400-\u9fff]', label):
                            continue
                        x0, y0 = np.maximum(0, np.floor(points.min(axis=0)).astype(int) - 1)
                        x1, y1 = np.minimum([pixels.width, pixels.height], np.ceil(points.max(axis=0)).astype(int) + 1)
                        if x1 <= x0 or y1 <= y0:
                            continue
                        rect = pdf.Rect((x0 + pixels.x) / 3, (y0 + pixels.y) / 3,
                                        (x1 + pixels.x) / 3, (y1 + pixels.y) / 3)
                        if any(rect.intersects(word) for word in occupied):
                            continue
                        lines.append((rect, label))
                    for rect, label in _labels(lines):
                        translation = self.translate(label)
                        if not translation or translation.casefold() == label.casefold():
                            continue
                        width = font.text_length(translation, fontsize=1)
                        size = min(rect.height * 0.72, rect.width * 0.97 / width)
                        if size < 5:
                            size = 5
                            rect.x1 = min(target_page.rect.x1, max(rect.x1, rect.x0 + width * size + 1))
                            if width * size > rect.width:
                                rect.x0 = max(target_page.rect.x0, rect.x1 - width * size - 1)
                            size = min(size, rect.width * 0.97 / width)
                        writer = pdf.TextWriter(target_page.rect)
                        writer.append((rect.x0, rect.y1 - rect.height * 0.18), translation, font=font, fontsize=size)
                        target_page.draw_rect(rect, color=None, fill=(1, 1, 1), overlay=True)
                        writer.write_text(target_page)
                        occupied.append(rect)
            result.save(output, garbage=3, deflate=True)
