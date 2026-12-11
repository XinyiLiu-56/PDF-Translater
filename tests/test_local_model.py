import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pdf_translater.local_model import local_model


class LocalModelTest(unittest.TestCase):
    def test_configured_local_endpoint_does_not_require_bundled_model(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.local").write_text(
                "OPENAI_BASE_URL=http://127.0.0.1:11434/v1/\nOPENAI_MODEL=other-model\n",
                encoding="utf-8",
            )
            with local_model(root) as api:
                self.assertEqual(api.base_url, "http://127.0.0.1:11434/v1")
                self.assertEqual(api.model, "other-model")
                self.assertTrue(api.direct_only)
            self.assertFalse((root / ".work").exists())

    def test_local_profile_cannot_silently_send_document_to_remote_provider(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.local").write_text(
                "OPENAI_BASE_URL=https://example.test/v1\nOPENAI_MODEL=other-model\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "本机回环地址"):
                with local_model(root):
                    self.fail("Remote endpoint was accepted as a local model")
