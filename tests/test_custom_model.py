import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from openai import APIStatusError

from pdf_translater.config import translation_client
from pdf_translater.custom_model import resolve_api, save_profile, saved_fields


class CustomModelTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_key_is_encrypted_and_bound_to_saved_address(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            key = "sample-key-for-local-test"
            api = resolve_api(path, "https://example.test/v1/", "first-model", key)
            save_profile(path, api)
            self.assertNotIn(key, path.read_text(encoding="utf-8"))
            self.assertEqual(saved_fields(path), (api.base_url, api.model))
            self.assertEqual(resolve_api(path, api.base_url, "second-model", "").api_key, key)
            with self.assertRaises(ValueError):
                resolve_api(path, "https://other.test/v1", api.model, "")
            path.unlink()
            self.assertEqual(saved_fields(path), ("", ""))

    def test_direct_client_ignores_proxy_and_does_not_follow_redirect(self):
        seen = []
        options = []

        def redirect(request):
            seen.append((request.url.path, request.headers.get("Authorization"),
                         request.headers.get("OpenAI-Organization")))
            return httpx.Response(307, headers={"Location": "/unexpected"})

        class MockClient(httpx.Client):
            def __init__(self, **kwargs):
                options.append((kwargs["trust_env"], kwargs["follow_redirects"]))
                super().__init__(transport=httpx.MockTransport(redirect), **kwargs)

        with TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            with self.assertRaises(ValueError):
                resolve_api(path, "http://example.test/v1", "model", "key")
            api = resolve_api(path, "https://example.test/v1", "model", "local-test-key")
        with patch.object(httpx, "Client", MockClient), patch.dict(os.environ, {"OPENAI_ORG_ID": "unrelated-org"}):
            with translation_client(api) as client:
                with self.assertRaises(APIStatusError) as exc:
                    client.chat.completions.create(
                        model=api.model, messages=[{"role": "user", "content": "Test"}]
                    )
                self.assertEqual(exc.exception.status_code, 307)
        self.assertEqual(options, [(False, False)])
        self.assertEqual(seen, [("/v1/chat/completions", "Bearer local-test-key", None)])
