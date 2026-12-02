# Slideproof

Slideproof 是在 Apple Silicon Mac 上本地运行的 PPT 翻译与排版校对工具。把演示文稿拖进浏览器，就可以在同一页切换原文和译文，修改段落、字号和文本框的位置，再导出选定语言的可编辑 PPTX 或 PDF。

## 安装与启动

需要 Apple Silicon Mac、Python 3.12 和支持 `TranslationSession(installedSource:target:)` 的 macOS SDK 与系统。已测试的配置是 macOS 26.6、Xcode Command Line Tools 和 Google Chrome。使用 Apple 离线翻译时，请先在系统设置中下载所需语言。

```sh
git clone https://github.com/SvenKunkka/slideproof.git
cd slideproof
python3.12 prepare.py
.venv/bin/python start.py
```

启动后用浏览器打开 [本机工作区](http://127.0.0.1:18472/)。下次也可以双击仓库里的「启动演示文稿翻译.command」。首次安装需要联网，脚本会建立独立 Python 环境、下载并校验翻译模型、准备签名的 LibreOffice 及编译 Swift 翻译桥。已安装官方 LibreOffice 的 Mac 会优先使用经签名校验的本机副本。

## 翻译一份演示文稿

1. 选择源语言和一个或多个目标语言，然后上传 PPTX。普通 PowerPoint 97–2003 PPT 会先在本机转换。可在「保留术语」中输入产品型号、品牌名等需要保留原文的词。
2. 打开一页，在原文和各语言之间切换。选中文本框或表格单元格可校对译文、调整字号和换行。文本框还可以调整位置、宽度和高度。橙色虚线提示可能的文字溢出。
3. 点「保存并审定」保留人工修改。翻译失败时可以逐段或逐页重试，重译会跳过已审定文字。
4. 选好导出语言，下载 PPTX 继续编辑，或下载 PDF 供审阅。预览和 PDF 都由 LibreOffice 排版，沿用原稿的画布比例。

## 语言、数据与格式

- 提供中文、英语、日语、法语。可用方向取决于本机语言包和已安装模型。中英日可使用 Apple Translation，英法可使用本地 OPUS-MT；应用也可通过英语中转。首次准备完成后，日常翻译和排版在本机执行。
- 网页服务监听本机回环地址，原稿、译文和审定结果保存在 `~/Library/Application Support/Slideproof/`。重新启动后可从「最近工程」继续。可通过 `SLIDEPROOF_DATA` 指定工程目录，通过 `SLIDEPROOF_PORT` 指定端口。
- 自动翻译普通文本框、文字占位符和表格段落。图片中的像素文字、组合对象、图表内部标签、母版和讲者备注沿用原稿。复杂富文本与旋转文字建议在导出前用排版预览复核。

## 试用与测试

以下命令会在 `qa/samples/` 生成两份原创样例，分别为 16∶9 英文稿和 4∶3 中文稿，可直接拖入工作区。

```sh
.venv/bin/python qa/fixtures.py
```

仓库还提供 Chrome 回归测试。要运行完整测试，请先生成上面的样例，再生成旧版 PPT 输入，并在单独的端口和目录启动测试服务。在仓库根目录执行：

```sh
office=".runtime/LibreOffice.app/Contents/MacOS/soffice"
profile="$(mktemp -d /tmp/slideproof-office.XXXXXX)"
"$office" "-env:UserInstallation=file://$profile" --headless --convert-to "ppt:MS PowerPoint 97" --outdir qa/samples "qa/samples/River notebook.pptx"
mv "qa/samples/River notebook.ppt" "qa/samples/Legacy observation.ppt"
SLIDEPROOF_PORT=18473 SLIDEPROOF_DATA="$PWD/qa/.work-release" .venv/bin/python start.py
.venv/bin/python qa/acceptance.py
.venv/bin/python qa/compare_renders.py
.venv/bin/python qa/recovery.py
.venv/bin/python qa/batch.py
```

测试需要 Google Chrome，以及中、英、日、法对应的测试用翻译路线。它会检查浏览器中翻译、人工审定、排版调整、重开和导出的结果。

## 开源许可与组件

Slideproof 源码采用 **GNU Affero General Public License v3.0**。完整条款见 [LICENSE](LICENSE)。第三方软件与模型的来源、署名和许可见 [THIRD_PARTY.md](THIRD_PARTY.md)。
