import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf as pdf
from filelock import FileLock

from pdf_translater import pipeline, translate
from pdf_translater.cancel import Cancellation, TranslationStopped
from pdf_translater.config import ApiConfig
from pdf_translater.layout import Layout, compose


def make_pdf(path: Path, count: int) -> None:
    with pdf.open() as document:
        for index in range(1, count + 1):
            page = document.new_page(width=400, height=280)
            page.insert_text(
                (20, 40), f"Lesson {index:03d}", fontsize=20, color=(0.5, 0, 0)
            )
            page.insert_text((20, 64), "Force F = m × a", fontsize=11)
            page.draw_rect(pdf.Rect(21, 80, 50, 100), fill=(0, 1, 0))
            pixels = pdf.Pixmap(pdf.csRGB, 2, 2, bytes([0, 0, 255]) * 4, False)
            page.insert_image(pdf.Rect(55, 80, 75, 100), pixmap=pixels)
        document.set_toc([[1, "Course", 1], [2, "End", count]])
        document.save(path)


def fake_engine(source, directory, api, *, update, **options):
    output = directory / "mono.pdf"
    update(50, "translation")
    with pdf.open(source) as translated:
        for page in translated:
            page.insert_text((130, 40), "中文译文", fontname="china-s", fontsize=18)
        translated.save(output)
    return output


class PipelineTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "lecture.pdf"
        self.env = self.root / ".env"
        self.env.write_text(
            "OPENAI_BASE_URL=http://127.0.0.1:1/v1\n"
            "OPENAI_API_KEY=local-test-key\nOPENAI_MODEL=local-test\n",
            encoding="utf-8",
        )
        self.options = {
            "output_dir": self.root / "output",
            "env_file": self.env,
            "work_dir": self.root / "work",
        }

    def test_resume_103_pages_and_reuse_for_other_layouts(self):
        make_pdf(self.source, 103)
        progress = []
        calls = 0

        def fail_second_batch(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("simulated interruption")
            return fake_engine(*args, **kwargs)

        with (
            patch.object(
                pipeline.engine, "translate_part", side_effect=fail_second_batch
            ),
            self.assertRaisesRegex(RuntimeError, "simulated interruption"),
        ):
            translate(self.source, **self.options)
        self.assertEqual(len(list(self.root.glob("work/jobs/*/pages-*.pdf"))), 1)
        self.assertEqual(list(self.root.glob("output/*.pdf")), [])

        with patch.object(
            pipeline.engine, "translate_part", side_effect=fake_engine
        ) as engine:
            default = translate(
                self.source, progress=progress.append, qps=3, workers=2, **self.options
            )
            self.assertEqual(engine.call_count, 8)
            self.assertEqual(engine.call_args.kwargs["qps"], 3)
            self.assertEqual(engine.call_args.kwargs["workers"], 2)
            two_rows = translate(self.source, layout=Layout.TWO_ROWS, **self.options)
            alternating = translate(
                self.source, layout=Layout.ALTERNATING, **self.options
            )
            chinese = translate(self.source, layout=Layout.CHINESE, **self.options)
            self.assertEqual(translate(self.source, **self.options), default)
            self.assertEqual(engine.call_count, 8)

        values = [event.fraction for event in progress]
        self.assertEqual(values, sorted(values))
        self.assertEqual(values[-1], 1)
        self.assertTrue(any("复用" in event.message for event in progress))
        with pdf.open(default) as document:
            self.assertEqual(document.page_count, 103)
            page = document[0]
            self.assertEqual(page.rect, pdf.Rect(0, 0, 800, 280))
            self.assertIn("Lesson 001", page.get_text(clip=pdf.Rect(0, 0, 400, 280)))
            self.assertIn("中文译文", page.get_text(clip=pdf.Rect(400, 0, 800, 280)))
            self.assertIn("Force F = m", page.get_text())
            self.assertTrue(page.get_images())
            self.assertTrue(page.get_drawings())
            spans = page.get_text("dict")["blocks"][0]["lines"][0]["spans"]
            self.assertEqual(spans[0]["size"], 20)
            self.assertNotEqual(spans[0]["color"], 0)
            self.assertEqual(document.get_toc(), [[1, "Course", 1], [2, "End", 103]])
        with pdf.open(two_rows) as document:
            self.assertEqual(document.page_count, 52)
            self.assertEqual(document[-1].rect, pdf.Rect(0, 0, 800, 560))
            self.assertIn(
                "Lesson 002", document[0].get_text(clip=pdf.Rect(0, 280, 400, 560))
            )
            self.assertEqual(document[-1].get_text(clip=pdf.Rect(0, 280, 800, 560)), "")
        with pdf.open(alternating) as document:
            self.assertEqual(document.page_count, 206)
            self.assertNotIn("中文", document[0].get_text())
            self.assertIn("中文译文", document[1].get_text())
            self.assertIn("Lesson 002", document[2].get_text())
        with pdf.open(chinese) as document:
            self.assertEqual(document.page_count, 103)
            self.assertIn("中文译文", document[-1].get_text())

    def test_stop_during_ocr_keeps_only_completed_batches_and_allows_retry(self):
        make_pdf(self.source, 3)
        options = dict(self.options, ocr=True, chunk_pages=1)
        token = Cancellation()
        ocr_calls = 0

        def stop_in_second_ocr(*args, ocr_input, cancel, **kwargs):
            nonlocal ocr_calls
            if ocr_input is None:
                return fake_engine(*args, **kwargs)
            ocr_calls += 1
            if ocr_calls == 2:
                self.assertIs(cancel, token)
                cancel.stop()
            return ocr_input

        with (
            patch.object(pipeline.engine, "translate_part", side_effect=stop_in_second_ocr),
            self.assertRaises(TranslationStopped),
        ):
            translate(self.source, cancel=token, **options)
        job = next((self.root / "work/jobs").iterdir())
        self.assertEqual([p.name for p in job.glob("pages-*.pdf")], ["pages-00001-00001.pdf"])
        self.assertFalse(any(p.is_dir() for p in job.iterdir()))
        self.assertFalse(list(self.root.glob("output/*.pdf")))

        with patch.object(
            pipeline.engine, "translate_part", side_effect=stop_in_second_ocr
        ) as engine:
            result = translate(self.source, **options)
        self.assertEqual(engine.call_count, 4)  # Two remaining pages, body + OCR.
        with pdf.open(result) as document:
            self.assertEqual(document.page_count, 3)

    def test_same_endpoint_lock_blocks_other_job(self):
        make_pdf(self.source, 2)
        api = ApiConfig.read(self.env)
        with patch.object(
            pipeline.engine, "translate_part", side_effect=fake_engine
        ) as engine:
            translate(self.source, pages="1", **self.options)
            provider = next((self.root / "work" / "providers").iterdir())
            with (
                FileLock(provider / "translation.lock", timeout=0),
                self.assertRaisesRegex(RuntimeError, "占用"),
            ):
                translate(self.source, pages="2", **self.options)
        self.assertEqual(engine.call_count, 1)
        self.assertEqual(api.model, "local-test")

    def test_blank_and_rotated_source_can_be_composed(self):
        mono = self.root / "mono.pdf"
        with pdf.open() as original:
            blank = original.new_page(width=400, height=280)
            self.assertFalse(blank.get_contents())
            rotated = original.new_page(width=400, height=280)
            rotated.insert_text((20, 40), "Rotate here", fontsize=22)
            rotated.set_rotation(90)
            original.save(self.source)
        with (
            pdf.open(self.source) as original,
            TemporaryDirectory(dir=self.root) as staging,
        ):
            fake_engine(
                self.source, Path(staging), None, update=lambda *_: None
            ).rename(mono)
            output = self.root / "combined.pdf"
            compose(original, 0, [mono], output, Layout.SIDE_BY_SIDE)
        with pdf.open(output) as result, pdf.open(self.source) as original:
            self.assertIn("中文", result[0].get_text())
            self.assertEqual(result[1].rect.width, 560)
            before = original[1].get_pixmap()
            after = result[1].get_pixmap(clip=pdf.Rect(0, 0, 280, 400))
            self.assertEqual((before.width, before.height), (after.width, after.height))
            self.assertEqual(before.samples, after.samples)

    def test_missing_configuration_does_not_create_job(self):
        make_pdf(self.source, 1)
        self.env.unlink()
        with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
            translate(self.source, **self.options)
        self.assertFalse((self.root / "work").exists())


if __name__ == "__main__":
    unittest.main()
