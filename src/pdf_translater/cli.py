import argparse
import sys
from pathlib import Path

from .layout import Layout
from .pipeline import Progress, translate


def main() -> int:
    parser = argparse.ArgumentParser(description="本地 PDF 中英翻译")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("translate", help="翻译一个或多个 PDF")
    run.add_argument("files", type=Path, nargs="+")
    run.add_argument("--output-dir", type=Path, default=Path("output"))
    run.add_argument("--source-lang", default="en")
    run.add_argument("--target-lang", default="zh-CN")
    run.add_argument("--layout", choices=list(Layout), default=Layout.SIDE_BY_SIDE)
    run.add_argument("--pages", help="从 1 开始的页码或连续范围，如 3 或 3-5")
    run.add_argument("--ocr", action="store_true", help="自动识别并翻译图中文字")
    run.add_argument("--qps", default=2, type=int)
    run.add_argument("--workers", default=2, type=int)
    run.add_argument("--chunk-pages", default=12, type=int)
    run.add_argument("--env-file", default=Path(".env"), type=Path)

    web = commands.add_parser("web", help="打开本地 WebUI")
    web.add_argument("--port", default=7860, type=int)
    args = parser.parse_args()
    try:
        if args.command == "web":
            from .web import launch

            launch(args.port)
            return 0

        last = None

        def update(event: Progress) -> None:
            nonlocal last
            current = (int(event.fraction * 100), event.message)
            if current != last:
                print(f"{current[0]:3d}%  {current[1]}", file=sys.stderr, flush=True)
                last = current

        for path in args.files:
            last = None
            print(f"文件  {path.name}", file=sys.stderr, flush=True)
            output = translate(
                path,
                args.target_lang,
                args.output_dir,
                source_lang=args.source_lang,
                layout=args.layout,
                pages=args.pages,
                ocr=args.ocr,
                qps=args.qps,
                workers=args.workers,
                chunk_pages=args.chunk_pages,
                env_file=args.env_file,
                progress=update,
            )
            print(output, flush=True)
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"执行失败  {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("任务已中断，可用相同参数恢复。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
