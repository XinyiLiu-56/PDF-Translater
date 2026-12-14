import hashlib
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as pdf
from filelock import FileLock, Timeout

from . import engine
from .cancel import Cancellation
from .config import ApiConfig
from .layout import Layout, compose, open_pdf, validate_part


@dataclass(frozen=True)
class Progress:
    fraction: float
    message: str


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _bounds(pages: str | None, count: int) -> tuple[int, int]:
    if not pages:
        return 0, count
    start, _, end = pages.strip().partition("-")
    try:
        lower, upper = int(start), int(end or start)
    except ValueError:
        raise ValueError("页码格式应为 2 或 2-5。") from None
    if not 1 <= lower <= upper <= count:
        raise ValueError(f"页码必须位于 1–{count} 且按升序排列。")
    return lower - 1, upper


def translate(
    input_path: str | Path,
    target_lang: str = "zh-CN",
    output_dir: str | Path = "./output",
    *,
    source_lang: str = "en",
    layout: Layout | str = Layout.SIDE_BY_SIDE,
    pages: str | None = None,
    ocr: bool = False,
    qps: int = 2,
    workers: int = 2,
    chunk_pages: int = 12,
    env_file: str | Path = ".env",
    work_dir: str | Path = ".work",
    api_config: ApiConfig | None = None,
    progress: Callable[[Progress], None] | None = None,
    cancel: Cancellation | None = None,
) -> Path:
    """Translate a PDF and return the path of the selected output layout.

    The page selector is a one-based page or inclusive range. Run the same
    request after an interruption to resume its completed PDF chunks.
    """
    cancel = cancel or Cancellation()
    cancel.check()
    if qps < 1 or workers < 1 or chunk_pages < 1:
        raise ValueError("QPS、并发数和每批页数必须为正整数。")
    mode = Layout(layout)
    source_lang = source_lang.strip()
    target_lang = target_lang.strip()
    if not source_lang or not target_lang:
        raise ValueError("请填写源语言和目标语言。")

    source_path = Path(input_path).resolve(strict=True)
    if not source_path.is_file() or source_path.suffix.lower() != ".pdf":
        raise ValueError("请选择 PDF 文件。")
    with open_pdf(source_path) as original:
        first, end = _bounds(pages, original.page_count)

    api = (
        api_config
        if api_config is not None
        else ApiConfig.read(Path(env_file).resolve())
    )
    work = Path(work_dir).resolve()
    destination = Path(output_dir).resolve()
    source_hash = _digest(source_path)
    cancel.check()
    job_key = hashlib.sha256(
        json.dumps(
            [
                2,
                source_hash,
                api.base_url,
                api.model,
                source_lang,
                target_lang,
                first,
                end,
                chunk_pages,
                *(['image-ocr-v3'] if ocr else []),
                *(['direct-model-v1'] if api.direct_only else []),
            ],
            ensure_ascii=True,
        ).encode()
    ).hexdigest()
    endpoint_key = hashlib.sha256(api.base_url.encode()).hexdigest()
    worker_home = work / "providers" / endpoint_key[:20]
    job = work / "jobs" / job_key
    job.mkdir(parents=True, exist_ok=True)
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f"{source_path.stem[:100]}.{job_key[:12]}.{mode.value}.pdf"
    last = 0.0

    def report(fraction: float, message: str) -> None:
        nonlocal last
        if fraction < 1:
            cancel.check()
        last = max(last, min(fraction, 1.0))
        if progress:
            progress(Progress(last, message))

    def finish() -> Path:
        report(1, "已完成")
        return output

    expected = {
        Layout.SIDE_BY_SIDE: end - first,
        Layout.TWO_ROWS: (end - first + 1) // 2,
        Layout.ALTERNATING: 2 * (end - first),
        Layout.CHINESE: end - first,
    }[mode]

    try:
        with FileLock(job / "run.lock", timeout=0):
            if output.exists():
                validate_part(output, expected)
                return finish()
            report(0, "正在准备 PDF")
            snapshot = job / "source.pdf"
            if not snapshot.exists():
                with TemporaryDirectory(dir=job) as staging:
                    copy = Path(staging) / "source.pdf"
                    shutil.copyfile(source_path, copy)
                    if _digest(copy) != source_hash:
                        raise ValueError("源 PDF 在读取过程中发生变化，请重新提交。")
                    copy.rename(snapshot)

            with open_pdf(snapshot) as original:
                translated = []
                for start in range(first, end, chunk_pages):
                    cancel.check()
                    stop = min(start + chunk_pages, end)
                    part = job / f"pages-{start + 1:05d}-{stop:05d}.pdf"
                    description = f"第 {start + 1}–{stop} 页"
                    if part.exists():
                        validate_part(part, stop - start)
                        report(
                            0.98 * (stop - first) / (end - first),
                            f"复用已完成的{description}",
                        )
                    else:

                        def part_progress(
                            percent: float,
                            stage: str,
                            start=start,
                            stop=stop,
                            description=description,
                        ) -> None:
                            completed = (
                                start
                                - first
                                + (stop - start) * max(0, min(100, percent)) / 100
                            )
                            report(
                                0.98 * completed / (end - first),
                                f"{description} · {stage}",
                            )

                        part_progress(0, "等待翻译引擎")
                        worker_home.mkdir(parents=True, exist_ok=True)
                        with (
                            FileLock(worker_home / "translation.lock", timeout=0),
                            TemporaryDirectory(dir=job) as staging,
                        ):
                            staging_path = Path(staging)
                            source = staging_path / "input.pdf"
                            with pdf.open() as subset:
                                subset.insert_pdf(
                                    original, from_page=start, to_page=stop - 1
                                )
                                subset.save(source)
                            def run_worker(ocr_input=None):
                                path = engine.translate_part(
                                    source, staging_path, api,
                                    home=worker_home,
                                    source_lang=source_lang,
                                    target_lang=target_lang,
                                    qps=qps,
                                    workers=workers,
                                    update=part_progress,
                                    cancel=cancel,
                                    ocr_input=ocr_input,
                                )
                                cancel.check()
                                validate_part(path, stop - start)
                                return path

                            translated_path = run_worker()
                            if ocr:
                                part_progress(98, "正在识别和回填图中文字")
                                translated_path = run_worker(translated_path)
                            cancel.check()
                            translated_path.rename(part)
                        part_progress(100, "已保存断点")
                    translated.append(part)

                report(0.98, "正在合成输出")
                with TemporaryDirectory(dir=destination) as staging:
                    result = Path(staging) / "output.pdf"
                    compose(original, first, translated, result, mode, cancel=cancel)
                    validate_part(result, expected)
                    cancel.check()
                    result.rename(output)
                return finish()
    except Timeout:
        raise RuntimeError(
            "已有任务占用本任务或同一 API 地址。当前进度已保留，可稍后重试。"
        ) from None
