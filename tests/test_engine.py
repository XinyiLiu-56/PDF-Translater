import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from unittest.mock import Mock

from pdf_translater.cancel import Cancellation, TranslationStopped
from pdf_translater.config import private_environment


def verify_translator(reuse: bool) -> None:
    import time
    from concurrent.futures import ThreadPoolExecutor
    from threading import Lock

    import httpx
    from pdf2zh_next.config.model import SettingsModel, TranslationSettings
    from pdf2zh_next.config.translate_engine_model import OpenAISettings
    from pdf2zh_next.translator import QPSRateLimiter
    from pdf2zh_next.translator.translator_impl.openai import OpenAITranslator

    settings = SettingsModel(
        translation=TranslationSettings(
            qps=5, pool_max_workers=2, lang_in="en", lang_out="zh-CN"
        ),
        translate_engine_settings=OpenAISettings(
            openai_base_url="http://127.0.0.1:1/v1",
            openai_api_key="fake",
            openai_model="simulated",
        ),
    )
    translator = OpenAITranslator(settings, QPSRateLimiter(5))
    lock = Lock()
    requests = []
    active = 0
    peak = 0

    def handler(request):
        nonlocal active, peak
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer fake"
        with lock:
            requests.append(time.monotonic())
            if len(requests) == 1:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "0.05"},
                    json={"error": {"message": "retry"}},
                )
            active += 1
            peak = max(peak, active)
        time.sleep(0.32)
        with lock:
            active -= 1
        return httpx.Response(
            200,
            json={
                "id": "mock",
                "created": 0,
                "model": "simulated",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "已翻译"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        translator.client = translator.client.with_options(http_client=client)
        assert translator.translate("cache me") == "已翻译"
        assert translator.translate("cache me") == "已翻译"
        if reuse:
            assert requests == [], requests
            return
        assert len(requests) == 2, requests
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert (
                list(
                    pool.map(
                        translator.translate, ["test one", "test two", "test three"]
                    )
                )
                == ["已翻译"] * 3
            )
        assert peak == 2, peak
        for earlier, later in zip(requests[2:], requests[3:], strict=False):
            assert later - earlier >= 0.17, requests


class EngineTest(unittest.TestCase):
    def test_stop_interrupts_only_the_registered_worker(self):
        task, other = Cancellation(), Cancellation()
        worker, unrelated = Mock(), Mock()
        worker.poll.return_value = unrelated.poll.return_value = None
        with other.watch(unrelated):
            with self.assertRaises(TranslationStopped), task.watch(worker):
                task.stop()
                worker.terminate.assert_called_once_with()
            other.check()
        unrelated.terminate.assert_not_called()
        with self.assertRaises(TranslationStopped), task.watch(Mock()):
            self.fail("A cancelled submission started another worker")

    def test_openai_retry_qps_concurrency_and_persistent_cache(self):
        with TemporaryDirectory() as directory:
            env = private_environment(Path(directory))
            for mode in ("populate", "reuse"):
                result = subprocess.run(
                    [sys.executable, __file__, mode],
                    env=env,
                    timeout=60,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    verify_translator(sys.argv[1] == "reuse")
