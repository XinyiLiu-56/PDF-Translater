import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values


@dataclass(frozen=True)
class ApiConfig:
    base_url: str = field(repr=False)
    api_key: str = field(repr=False)
    model: str
    timeout_seconds: int = 60
    direct_only: bool = False

    @classmethod
    def read(cls, path: Path, *, local: bool = False) -> "ApiConfig":
        values = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
        keys = ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL")
        settings = [str(values.get(key) or "").strip() for key in keys]
        if local and not settings[1]:
            settings[1] = "local"
        missing = [key for key, value in zip(keys, settings, strict=True) if not value]
        if missing:
            raise ValueError(f"请在本地 {path} 填写 {', '.join(missing)}。")
        try:
            url = urlsplit(settings[0])
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.username
                or url.password
                or url.query
                or url.fragment
                or url.path.rstrip("/").endswith("/chat/completions")
            ):
                raise ValueError
            _ = url.port
        except ValueError:
            raise ValueError(
                "OPENAI_BASE_URL 应为服务商的 API 根地址，例如 https://example.com/v1。"
            ) from None
        if local:
            if url.hostname not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError(".env.local 必须使用本机回环地址。远程服务请使用 .env。")
            return cls(settings[0].rstrip("/"), settings[1], settings[2], timeout_seconds=180, direct_only=True)
        return cls(settings[0].rstrip("/"), settings[1], settings[2])


def translation_client(api: ApiConfig):
    import httpx
    from openai import OpenAI

    options = {}
    if api.direct_only:
        expected = httpx.URL(api.base_url.rstrip("/") + "/chat/completions")

        def check_destination(request: httpx.Request) -> None:
            if request.method != "POST" or request.url != expected:
                raise RuntimeError("自定义模型请求超出了指定的翻译接口。")
            request.headers.pop("OpenAI-Organization", None)
            request.headers.pop("OpenAI-Project", None)

        options["http_client"] = httpx.Client(
            follow_redirects=False,
            trust_env=False,
            event_hooks={"request": [check_destination]},
        )
    return OpenAI(base_url=api.base_url, api_key=api.api_key,
                  timeout=api.timeout_seconds, **options)


def private_environment(home: Path) -> dict[str, str]:
    # Both locked upstream packages derive their cache paths from Path.home().
    home.mkdir(parents=True, exist_ok=True)
    return {**os.environ, "USERPROFILE": str(home), "PYTHONUTF8": "1"}
