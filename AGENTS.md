# PDF-Translater

- 项目路径以当前仓库为准。使用 uv 和独立 `.venv`。依赖变更后重新运行 `uv lock` 并核对 Windows 安装。
- CLI、WebUI 和 Python 接口共用 `pdf_translater.translate`。排版合成复用单语译文与断点文件。
- 维护四种排版模式 `side-by-side`、`two-rows`、`alternating` 和 `chinese`。保留可搜索的 PDF 文本及矢量页面内容。
- WebUI 默认选择本地模型，采用原文和译文交替排版（`alternating`），开启图中文字 OCR。CLI 和 Python 接口默认读取 `.env`，采用左右对照排版（`side-by-side`），关闭 OCR。
- 执行翻译前，核对所选模型、实际服务位置、排版、OCR 开关及文件和页码范围。用户指定本地处理时，核实服务地址指向本机回环地址（`127.0.0.1`、`localhost` 或 `::1`）。本地服务不可用时说明原因，不得擅自切换到远程服务。
- 运行 `python -m unittest discover -s tests -v` 前先激活项目环境，或通过项目的 uv 执行。
- 通用远程和本地配置分别放在 `.env` 和 `.env.local`。WebUI 自定义模型可单次使用，或用当前 Windows 用户的 DPAPI 加密保存密钥。自动化测试仅使用本地模拟服务。任何面向真实服务的批量翻译都需要用户另行批准。
- Git 可管理项目代码、锁文件、配置模板、文档、测试和 `examples/` 中明确指定的演示样本。其他用户 PDF、缓存、密钥和虚拟环境留在本地。用户授权后才配置远端。
