# PDF-Translater

- 项目路径以当前仓库为准。使用 uv 和独立 `.venv`。依赖变更后重新运行 `uv lock` 并核对 Windows 安装。
- CLI、WebUI 和 Python 接口共用 `pdf_translater.translate`。排版合成复用单语译文与断点文件。
- 维护四个输出模式：`side-by-side`（默认）、`two-rows`、`alternating`、`chinese`。保留可搜索的 PDF 文本及矢量页面内容。
- 运行 `python -m unittest discover -s tests -v` 前先激活项目环境，或通过项目的 uv 执行。
- 通用远程和本地配置分别放在 `.env` 和 `.env.local`。WebUI 自定义模型可单次使用，或用当前 Windows 用户的 DPAPI 加密保存密钥。自动化测试仅使用本地模拟服务。任何面向真实服务的批量翻译都需要用户另行批准。
- Git 可管理项目代码、锁文件、配置模板、文档、测试和 `examples/` 中明确指定的演示样本。其他用户 PDF、缓存、密钥和虚拟环境留在本地。用户授权后才配置远端。
