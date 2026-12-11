"""PDFMathTranslate-next adapter. Credentials are passed only on worker stdin."""

import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

from .config import ApiConfig, private_environment


class EngineError(RuntimeError):
    pass


def translate_part(
    source: Path,
    directory: Path,
    api: ApiConfig,
    *,
    home: Path,
    source_lang: str,
    target_lang: str,
    qps: int,
    workers: int,
    update: Callable[[float, str], None],
) -> Path:
    request = json.dumps(
        {
            "source": str(source),
            "directory": str(directory),
            "api": asdict(api),
            "source_lang": source_lang,
            "target_lang": target_lang,
            "qps": qps,
            "workers": workers,
        }
    )
    env = private_environment(home)
    if urlsplit(api.base_url).hostname in {"localhost", "127.0.0.1", "::1"}:
        env["NO_PROXY"] = ",".join(
            filter(None, (env.get("NO_PROXY"), "localhost", "127.0.0.1", "::1"))
        )
    with subprocess.Popen(
        [sys.executable, "-m", "pdf_translater.worker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        result = None
        error = None
        try:
            process.stdin.write(request)
            process.stdin.close()
            for line in process.stdout:
                if not line.startswith("PDF_TRANSLATER "):
                    continue
                event = json.loads(line.removeprefix("PDF_TRANSLATER "))
                if event["type"] == "progress":
                    update(event["percent"], event["stage"])
                elif event["type"] == "finish":
                    result = Path(event["path"])
                elif event["type"] == "error":
                    error = event["category"]
            if process.wait() != 0 or result is None:
                raise EngineError(
                    f"翻译引擎失败（{error or 'worker exit'}）。已完成的批次会保留。"
                )
        finally:
            if process.poll() is None:
                process.kill()
        return result
