import atexit
import json
import os
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

from filelock import FileLock, Timeout

from .cancel import Cancellation
from .config import ApiConfig

HOST = "127.0.0.1"
PORT = 8080
MODEL_NAME = "hy-mt3-7b"
MODEL_FILE = "Hy-MT3-7B-Q4_K_M.gguf"


def _ready_api(
    port: int, process: subprocess.Popen | None, log_file: Path, cancel: Cancellation
) -> ApiConfig:
    origin = f"http://{HOST}:{port}"
    client = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        cancel.check()
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"本地混元启动失败，请查看日志 {log_file}。")
        try:
            with client.open(f"{origin}/health", timeout=2) as response:
                if json.load(response).get("status") != "ok":
                    raise RuntimeError(
                        f"端口 {port} 上的服务不是可用的 llama.cpp 服务。"
                    )
            with client.open(f"{origin}/v1/models", timeout=2) as response:
                names = {item["id"] for item in json.load(response).get("data", [])}
        except HTTPError as exc:
            if exc.code != 503:
                raise RuntimeError(
                    f"无法访问端口 {port} 上的本地混元服务（HTTP {exc.code}）。"
                ) from None
        except (URLError, TimeoutError):
            pass
        except (TypeError, ValueError, KeyError, AttributeError):
            raise RuntimeError(
                f"端口 {port} 上的服务未返回 llama.cpp 模型信息。"
            ) from None
        else:
            for name in (MODEL_NAME, MODEL_FILE):
                if name in names:
                    return ApiConfig(f"{origin}/v1", "local", name, timeout_seconds=180)
            raise RuntimeError(
                f"端口 {port} 上没有 Hy-MT3-7B 模型。请检查已启动的模型服务。"
            )
        time.sleep(0.5)
    raise RuntimeError(
        f"本地混元在 90 秒内未就绪，请检查端口 {port} 或日志 {log_file}。"
    )


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def local_model(root: Path, port: int = PORT, *, cancel: Cancellation | None = None) -> Iterator[ApiConfig]:
    """Use an existing local endpoint, or own the model process for this submission."""
    cancel = cancel or Cancellation()
    cancel.check()
    profile = root / ".env.local"
    if profile.is_file():
        yield ApiConfig.read(profile, local=True)
        return

    work = root / ".work" / "local-model"
    work.mkdir(parents=True, exist_ok=True)
    log_file = work / "llama-server.log"
    try:
        with FileLock(work / "run.lock", timeout=0):
            with socket.socket() as probe:
                probe.settimeout(0.5)
                listening = probe.connect_ex((HOST, port)) == 0
            if listening:
                yield _ready_api(port, None, log_file, cancel)
                return

            install = root / ".llama.cpp"
            model = install / "models" / MODEL_FILE
            if not model.is_file():
                raise RuntimeError(
                    "请先启动自己的本地模型服务，再将 .env.local.example 复制为 .env.local 并填写地址和模型。"
                    "也可以在网页中选择远程 API 或自定义模型。"
                )
            candidates = [
                install / "llama-server.exe",
                *sorted(
                    install.glob("llama-*-bin-win-cuda-*-x64/llama-server.exe"),
                    key=lambda path: (path.stat().st_mtime, path.parent.name),
                    reverse=True,
                ),
            ]
            server = next((path for path in candidates if path.is_file()), None)
            if server is None:
                raise RuntimeError(f"未找到 llama-server.exe，请检查 {install}。")

            env = os.environ.copy()
            _, _, build_suffix = server.parent.name.partition("-bin-win-")
            if build_suffix:
                dlls = install / f"cudart-llama-bin-win-{build_suffix}"
                if dlls.is_dir():
                    env["PATH"] = str(dlls) + os.pathsep + env.get("PATH", "")
            command = [
                str(server),
                "-m",
                str(model),
                "--alias",
                MODEL_NAME,
                "--host",
                HOST,
                "--port",
                str(port),
                "-c",
                "8192",
                "-np",
                "1",
                "-ngl",
                "auto",
                "--jinja",
                "--temp",
                "0.7",
                "--top-p",
                "0.6",
                "--top-k",
                "20",
                "--repeat-penalty",
                "1.05",
            ]
            with (
                log_file.open("wb") as log,
                subprocess.Popen(
                    command,
                    cwd=server.parent,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                ) as process,
            ):
                atexit.register(_stop, process)
                try:
                    yield _ready_api(port, process, log_file, cancel)
                finally:
                    atexit.unregister(_stop)
                    _stop(process)
    except Timeout:
        raise RuntimeError("另一个任务正在使用本项目的本地混元服务。") from None
