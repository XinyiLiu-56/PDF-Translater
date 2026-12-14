# PDF-Translater

在 Windows 上将 PDF 翻译为中英对照文档。支持自选 OpenAI 兼容接口、原位排版和图中文字 OCR。WebUI 默认使用本地模型、开启 OCR，并按原文和译文交替输出。

![合成示例第二页。左侧为英文，右侧为中文，位图中的标注也已翻译](examples/preview.png)

## 第一次运行

1. 下载仓库 ZIP 并解压，或克隆仓库。在解压后的项目目录打开 PowerShell。
2. 安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)。项目锁定 Windows x64 和 Python 3.13。uv 可在同步依赖时安装所需 Python。
3. 安装依赖并启动。

```powershell
uv sync --locked
.\start.cmd web
```

打开 [本地 WebUI](http://127.0.0.1:7860/)。之后也可以双击项目内的 `Open-PDF-Translater.bat`。要从桌面启动，可为这个 BAT 创建桌面快捷方式。

## 配置翻译模型

选择一种接入方式即可。项目支持 OpenAI 兼容的 Chat Completions 接口。Base URL 填到接口根路径为止，例如 `https://api.example.com/v1`。

| 网页选项 | 首次配置 |
| --- | --- |
| **本地模型** | 先启动自选模型服务，将 `.env.local.example` 复制成 `.env.local`，填写本机 Base URL 和模型 ID。本机服务无鉴权时，模板中的 `local` 可保留。 |
| **远程 API（.env）** | 将 `.env.example` 复制成 `.env`，填写服务商的 Base URL、模型 ID 和 API Key。打开网页后选择此项。 |
| **自定义模型** | 直接在网页填写这三项。可单次使用，也可将一套配置保存到当前 Windows 用户账户。 |

两份配置文件使用同一组变量。远程地址使用服务商提供的 HTTPS 地址，本地配置使用 `127.0.0.1`、`localhost` 或 `::1`。

```dotenv
OPENAI_BASE_URL=
OPENAI_MODEL=
OPENAI_API_KEY=
```

WebUI 监听本机回环地址。远程翻译会把正文和 OCR 提取出的待译内容发送给所选服务。本地模型处理在本机。网页保存的自定义 Key 由 Windows DPAPI 加密，文件保存于 `%LOCALAPPDATA%\PDF-Translater\custom-model.json`。重新打开页面时可回显地址和模型名，Key 输入框保持空白。可以在网页删除已保存的配置。

首次翻译可能需要下载版面模型和字体。要离线运行，请先完成依赖安装，并使用本地模型成功跑一次小样本以准备资源。

## 用示例跑一次

先下载 [两页合成 PDF](examples/sample-input.pdf)，在 WebUI 上传，选择配置好的模型，点击「开始翻译」。页码从 1 开始，可填 `1` 或 `1-2`，留空处理整份文件。结果保存在 `output/`。

| 样例 | 实际运行设置 | 验证内容 |
| --- | --- | --- |
| [本地混元双语示例](examples/sample-local-side-by-side.pdf) | Hy-MT3-7B Q4_K_M + llama.cpp，两页，左英右中，OCR 开启 | 正文和公式排版，第二页位图内的「太阳能板」「电池」等中文标注可搜索 |
| [远程接口交替示例](examples/sample-api-alternating.pdf) | DeepSeek API，仅第 1 页，原文与译文交替 | 同一源页输出英文和中文两张，正文可搜索 |

以上两种模型用于展示实际运行结果。部署时可换用自己的 OpenAI 兼容模型。

**复现本地示例。** 在 llama.cpp 中加载自己的 GGUF 模型，通过 `llama-server` 提供本机接口。例如：

```powershell
.\llama-server.exe -m 'C:\models\example.gguf' --alias my-model --host 127.0.0.1 --port 8080
```

在项目的 `.env.local` 写入 `OPENAI_BASE_URL=http://127.0.0.1:8080/v1` 和 `OPENAI_MODEL=my-model`。已按早期混元示例布局安装运行时的用户也可继续使用原来的自动启动方式。

**复现远程示例。** 将接口配置写入 `.env`，选择「远程 API（.env）」，页码填 `1`，排版选择「原文和译文交替」。

生成示例源文件的脚本在 [examples/generate.py](examples/generate.py)。运行 `uv run --locked python examples/generate.py` 可重新生成。

### 真实课件 OCR 示例

[《第三章血液》两页左右对照](examples/real-blood-ocr.pdf) 复用本地混元与 OCR 的既有试译结果。左侧是原页，右侧是译页。页码对应原课件，样本 PDF 只包含这两页。

| 原课件页码 | 场景 | 结果 |
| --- | --- | --- |
| [第 15 页](examples/real-blood-ocr.pdf#page=1) | 正文与渗透压示意图混排 | 「等渗」「低渗」「高渗」等图内标注已回填并可搜索，跨行说明合并翻译，H₂O 保留原样。 |
| [第 47 页](examples/real-blood-ocr.pdf#page=2) | 带多条引线的血小板结构图 | 覆盖优先的处理把回填标注从 2 处增加到 11 处，包括微管、质膜、线粒体和糖原。右侧底框可能遮住部分引线，可查看左侧原图。 |

## 命令行与 Python

```powershell
.\start.cmd translate .\examples\sample-input.pdf --pages 1 --layout alternating
.\start.cmd translate .\examples\sample-input.pdf --env-file .env.local --layout side-by-side --ocr
```

CLI 默认读取 `.env`。接已启动的本机服务时可用 `--env-file .env.local`。若服务无鉴权，CLI 配置保留模板中的 `OPENAI_API_KEY=local`。

```python
from pdf_translater import translate

output = translate(
    "examples/sample-input.pdf",
    pages="1-2",
    layout="side-by-side",
    ocr=True,
    env_file=".env.local",
)
print(output)
```

| 排版 | 页面顺序 |
| --- | --- |
| `alternating`（WebUI 默认） | 每个源页依次输出原文、译文 |
| `side-by-side`（CLI 和 Python 默认） | 每页左原文、右译文 |
| `two-rows` | 每页上下排列两组左右对照 |
| `chinese` | 只输出译文 |

## 停止翻译

选错设置时，在提交任务的网页中点击 **停止翻译**。等「任务状态」显示「已停止」后，就可以修改设置并重新开始。关闭网页不会主动发送停止指令。

- 可以取消正在排队的任务，也可以中止正文翻译或图中文字 OCR。一次提交多份 PDF 时，后续文件也会停止，已完成的译稿仍可下载。
- WebUI 会保留完整批次的断点，默认每批 12 页。未完成的批次需要重新处理。停止后网页服务仍可使用，已发送的远程请求仍可能计费。

## OCR 与断点续跑

- RapidOCR 在 CPU 上识别图中文字，识别出的文字交给所选模型翻译，再将可搜索的文字写入译页。覆盖优先的回填可能遮住局部图形。使用对照排版可随时查原图。低置信度标注和复杂公式仍建议对照检查。
- 翻译以批次保存进度。同一源文件、模型、地址、页码范围和 OCR 设置再次提交时，项目会复用已完成的批次。只换输出排版可复用已有译文。
- 双击启动遇到问题时，在项目目录运行 `.\start.cmd web` 查看终端输出。桌面启动器的日志位于 `.work/desktop-web.log` 和 `.work/desktop-web-error.log`。若 7860 被其他服务占用，可运行 `.\start.cmd web --port 7861`。

## 测试与上游依赖

使用 `uv run --locked python -m unittest discover -s tests -v` 运行测试。自动化测试使用模拟接口。

版面重建依赖 [PDFMathTranslate-next](https://pypi.org/project/pdf2zh-next/)、[BabelDOC](https://pypi.org/project/BabelDOC/) 与 [PyMuPDF](https://pypi.org/project/PyMuPDF/)。具体版本见 `uv.lock`，各依赖许可证以相应发布包为准。
