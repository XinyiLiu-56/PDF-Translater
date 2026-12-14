"""Run one locked-engine job in a disposable, project-local process."""

import asyncio
import json
import logging
import sys
import tempfile
from contextlib import aclosing
from pathlib import Path

from .config import ApiConfig, translation_client


def emit(event: dict) -> None:
    print("PDF_TRANSLATER " + json.dumps(event, ensure_ascii=True), flush=True)


def make_config(request: dict):
    from pdf2zh_next.config.model import PDFSettings, SettingsModel, TranslationSettings
    from pdf2zh_next.config.translate_engine_model import OpenAISettings
    from pdf2zh_next.high_level import create_babeldoc_config

    api = request["api"]
    direct_only = api.get("direct_only", False)
    engine = OpenAISettings(
        openai_base_url=api["base_url"],
        openai_api_key="local-placeholder" if direct_only else api["api_key"],
        openai_model=api["model"],
        openai_timeout=str(api["timeout_seconds"]),
    )
    settings = SettingsModel(
        translation=TranslationSettings(
            output=request["directory"],
            lang_in=request["source_lang"],
            lang_out=request["target_lang"],
            qps=request["qps"],
            pool_max_workers=request["workers"],
            no_auto_extract_glossary=True,
            custom_system_prompt=(
                "You are an accurate document translator. Keep equations and mathematical "
                "notation exactly as written, including variables and formula placeholders. "
                "Translate surrounding prose and follow the requested output format."
            ),
        ),
        pdf=PDFSettings(no_dual=True, watermark_output_mode="no_watermark"),
        translate_engine_settings=engine,
        term_extraction_engine_settings=engine,
    )
    settings.validate_settings()
    source = Path(request["source"])
    if not direct_only:
        return create_babeldoc_config(settings, source)

    from unittest.mock import patch

    from pdf2zh_next.translator.translator_impl import openai as backend

    class DirectTranslator(backend.OpenAITranslator):
        def __init__(self, settings, rate_limiter):
            super().__init__(settings, rate_limiter)
            self.client.close()
            self.client = translation_client(ApiConfig(**api))

    # The upstream factory tests the connection during creation. Install the
    # restricted client before its first request in this disposable process.
    with patch.object(backend, "OpenAITranslator", DirectTranslator):
        return create_babeldoc_config(settings, source)


async def run(request: dict) -> None:
    from babeldoc.format.pdf.high_level import async_translate

    config = make_config(request)
    async with aclosing(async_translate(config)) as stream:
        async for event in stream:
            match event["type"]:
                case "progress_start" | "progress_update" | "progress_end":
                    emit(
                        {
                            "type": "progress",
                            "percent": float(event.get("overall_progress", 0)),
                            "stage": str(event.get("stage", "")),
                        }
                    )
                case "error":
                    error = event.get("error")
                    raise RuntimeError(
                        type(error).__name__
                        if isinstance(error, Exception)
                        else "BabelDOC"
                    )
                case "finish":
                    translated = event["translate_result"].mono_pdf_path
                    if translated is None:
                        raise RuntimeError("BabelDOC did not produce a monolingual PDF")
                    emit({"type": "finish", "path": str(translated)})
                    return
    raise RuntimeError("No translation result")


def main() -> int:
    logging.disable(logging.CRITICAL)
    try:
        request = json.load(sys.stdin)
        tempfile.tempdir = request["directory"]
        if request.get("ocr_input"):
            from .ocr import ImageOCR

            output = Path(request["directory"]) / "with-ocr.pdf"
            ocr = ImageOCR(ApiConfig(**request["api"]), request["qps"], request["target_lang"])
            try:
                ocr.apply(Path(request["source"]), Path(request["ocr_input"]), output)
            finally:
                ocr.close()
            emit({"type": "finish", "path": str(output)})
            return 0
        emit(
            {"type": "progress", "percent": 0, "stage": "正在初始化翻译引擎和版面资源"}
        )
        asyncio.run(run(request))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        # Error text can include response bodies or sensitive settings.
        emit({"type": "error", "category": type(exc).__name__})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
