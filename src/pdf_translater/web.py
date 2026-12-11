import os
from contextlib import nullcontext
from pathlib import Path

from .custom_model import profile_path, resolve_api, save_profile, saved_fields
from .layout import Layout
from .local_model import local_model
from .pipeline import Progress, translate


def launch(port: int) -> None:
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    os.environ["GRADIO_TEMP_DIR"] = str(Path(".work/web").resolve())
    import gradio as gr
    from openai import APIError

    root = Path.cwd()
    profile = profile_path()
    progress_tracker = gr.Progress()

    def load_custom():
        try:
            url, model = saved_fields(profile)
            return url, model, "已保存本机配置。API Key 留空可复用。" if url else ""
        except ValueError as exc:
            return "", "", str(exc)

    def submit(
        files,
        provider,
        layout,
        source,
        target,
        pages,
        ocr,
        qps,
        workers,
        custom_url,
        custom_name,
        custom_key,
        progress=progress_tracker,
    ):
        if not files:
            raise gr.Error("请先选择 PDF。")
        if provider not in {"deepseek", "local", "custom"}:
            raise gr.Error("请选择翻译模型。")

        results = []
        try:
            if provider == "local":
                progress(0, desc="正在连接本地模型")
                connection = local_model(root)
                qps = workers = 1
            elif provider == "custom":
                connection = nullcontext(resolve_api(profile, custom_url, custom_name, custom_key))
                yield gr.skip(), ""
            else:
                connection = nullcontext()

            with connection as api_config:
                for index, path in enumerate(files):

                    def update(event: Progress, index=index) -> None:
                        progress(
                            (index + event.fraction) / len(files),
                            desc=f"{index + 1}/{len(files)} · {event.message}",
                        )

                    result = translate(
                        path,
                        target,
                        layout=layout,
                        source_lang=source,
                        pages=pages,
                        ocr=ocr,
                        qps=int(qps),
                        workers=int(workers),
                        api_config=api_config,
                        progress=update,
                    )
                    results.append(str(result))
                    yield list(results), gr.skip()
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            message = f"翻译服务请求失败（HTTP {status}）。" if status else "翻译服务连接失败。"
            raise gr.Error(message) from None
        except (OSError, RuntimeError, ValueError) as exc:
            raise gr.Error(str(exc)) from None

    def concurrency_defaults(provider):
        local = provider == "local"
        return (
            gr.update(value=1 if local else 2, interactive=not local),
            gr.update(value=1 if local else 2, interactive=not local),
            gr.update(visible=provider == "custom"),
        )

    def save_custom(url, model, key):
        try:
            save_profile(profile, resolve_api(profile, url, model, key))
        except (OSError, ValueError) as exc:
            raise gr.Error(str(exc)) from None
        return "已保存到本机。下次可将 API Key 留空。", ""

    def clear_custom():
        try:
            profile.unlink(missing_ok=True)
        except OSError:
            raise gr.Error("未能清除本机配置。") from None
        return "", "", "", "已清除本机保存的配置。"

    with gr.Blocks(title="PDF Translater", analytics_enabled=False) as app:
        gr.Markdown("# PDF Translater")
        files = gr.File(label="待翻译 PDF", file_count="multiple", file_types=[".pdf"])
        provider = gr.Radio(
            choices=[
                ("远程 API（.env）", "deepseek"),
                ("本地模型", "local"),
                ("自定义模型", "custom"),
            ],
            value="local",
            label="翻译模型",
        )
        with gr.Group(visible=False) as custom_settings:
            custom_url = gr.Textbox(label="API Base URL", placeholder="https://example.com/v1")
            custom_name = gr.Textbox(label="模型名称", placeholder="服务商提供的模型 ID")
            custom_key = gr.Textbox(label="API Key", type="password", placeholder="可仅使用一次，或保存到本机")
            with gr.Row():
                save = gr.Button("保存到本机")
                clear = gr.Button("清除本机配置")
            custom_status = gr.Markdown()
            save.click(save_custom, [custom_url, custom_name, custom_key], [custom_status, custom_key], api_name=False)
            clear.click(clear_custom, outputs=[custom_url, custom_name, custom_key, custom_status], api_name=False)
        app.load(load_custom, outputs=[custom_url, custom_name, custom_status], queue=False, api_name=False)
        with gr.Row():
            layout = gr.Dropdown(
                [
                    ("左英右中 · 单行", Layout.SIDE_BY_SIDE.value),
                    ("左英右中 · 双行", Layout.TWO_ROWS.value),
                    ("原文和译文交替", Layout.ALTERNATING.value),
                    ("纯中文", Layout.CHINESE.value),
                ],
                label="输出排版",
                value=Layout.ALTERNATING.value,
            )
            pages = gr.Textbox(label="页码范围", placeholder="全部页，或填写 3-5")
            ocr = gr.Checkbox(label="自动 OCR 图中文字", value=True)
        with gr.Accordion("语言和并发设置", open=False), gr.Row():
            source = gr.Textbox(label="源语言", value="en")
            target = gr.Textbox(label="目标语言", value="zh-CN")
            qps = gr.Slider(1, 12, value=1, step=1, interactive=False, label="每秒请求数")
            workers = gr.Slider(1, 12, value=1, step=1, interactive=False, label="并发数")
        provider.change(concurrency_defaults, provider, [qps, workers, custom_settings], queue=False)
        start = gr.Button("开始翻译", variant="primary")
        outputs = gr.File(label="下载结果", file_count="multiple")
        start.click(
            submit,
            [files, provider, layout, source, target, pages, ocr, qps, workers, custom_url, custom_name, custom_key],
            [outputs, custom_key],
            concurrency_limit=1,
            api_name=False,
        )
    app.queue().launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        inbrowser=False,
        show_error=False,
        max_file_size="500mb",
        blocked_paths=[
            str(root / ".env"),
            str(root / ".env.local"),
            str(root / ".git"),
            str(root / ".venv"),
            str(root / ".tools"),
            str(root / ".llama.cpp"),
            str(root / ".work" / "jobs"),
            str(root / ".work" / "providers"),
            str(root / ".work" / "local-model"),
            str(profile.parent),
        ],
    )
