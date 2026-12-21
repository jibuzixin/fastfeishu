# 新版文档（Docx）

`FeiShuDocx` 对应一篇[飞书新版文档](https://open.feishu.cn/document/server-docs/docs/docs/docx-v1/docx-overview)。只需要内容时用 `read_text()`。需要保留层级、样式或定位段落时，读取文档块。每个段落、标题、图片都有自己的 `block_id`，根块的 ID 等于 `document_id`。

| 想完成的任务 | 从这里开始 |
| --- | --- |
| 打开文档、读取纯文本或文档块 | [读取文档](#读取文档) |
| 在指定目录新建文档 | [指定文件夹](#指定新文档所在文件夹) · [绑定文件夹](drive.md#绑定文件夹) |
| 保留模板，生成一份新报告 | [复制与替换](#复制文档并替换模板) · [完整周报示例](#用模板生成带电子表格的周报) |
| 按标题读取或插入表格 | [查找电子表格](#按所属标题查找电子表格) · [插入电子表格](#按标题或占位符插入) |
| Markdown 与文档互转 | [读取和导出](#读取和导出-markdown) · [覆盖或追加](#写入-markdown) · [处理图片](#自动上传图片) |
| 修改页面标题、段落或嵌套结构 | [标题](#设置文档标题) · [段落](#追加和修改段落) · [文档块](#批量和嵌套操作) |

> `write_markdown()` 默认覆盖正文。保留原有内容时传 `mode="append"`。只填模板变量时用 `replace_placeholder()`，避免整篇重写。

## 应用权限

- 沿用[快速上手](getting-started.md)中的 `FS_APP_ID` 和 `FS_APP_SECRET`，也可在构造或创建文档时传入 `app_id` 和 `app_secret`。工具包以应用身份访问。
- 只读场景可申请 `docx:document:readonly`，需要创建、读取和编辑时可申请 `docx:document`。还要确保应用本身有目标文档的阅读或编辑权限。已有的电子表格授权不涵盖新版文档。
- 打开 `/wiki/` 链接会额外调用[获取知识库节点信息](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/wiki-v2/space/get_node)，需要相应权限，例如 `wiki:node:read`。只接受实际类型为 `docx` 的节点。直接传 ID 时请传文档的 `obj_token`，不要传知识库节点 ID。

## 读取文档

```python
from fastfeishu.core import FeiShuDocx

doc = FeiShuDocx("https://example.feishu.cn/docx/DocID", readonly=True)
info = doc.get_metadata()
print(doc.document_id, info["title"], info["revision_id"])
print(doc.read_text())

# 直接子块的顺序就是插入、删除时的索引顺序
for index, block in enumerate(doc.iter_children()):
    print(index, block["block_id"], block["block_type"])
```

也可以传 `FeiShuDocx("DocID")` 或 `FeiShuDocx("https://example.feishu.cn/wiki/NodeID")`。链接中的查询参数和锚点会被忽略。旧版 `/doc/` 和电子表格链接不适用。

| 方法 | 返回内容 |
| --- | --- |
| `read_text(lang=0)` | 全文字符串。`lang=1` 时提及的用户使用英文名 |
| `get_metadata()` | 含标题、文档 ID、最新版本号的字典 |
| `get_block(block_id)` | 指定块的字典 |
| `iter_blocks()` | 遍历整篇文档的块，包括根块 |
| `iter_children(parent_id=None)` | 默认只遍历直接子块。设置 `with_descendants=True` 时按先序遍历父块自身及其所有后代 |

两个迭代器自动翻页，每页默认 500 个块，可传 `page_size=1` 到 `500`。读取块时可指定 `revision_id`，默认 `-1` 使用最新版本。读取历史版本需要编辑权限。

## 读取和导出 Markdown

默认优先调用飞书的[获取云文档内容](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/docs-v1/content/get)接口。请求 `GET /open-apis/docs/v1/content`，通过 `doc_token`、`doc_type=docx` 和 `content_type=markdown` 获取 `data.content`。应用需要 `docs:document.content:read` 权限及目标文档的阅读权限。

```python
from fastfeishu.core import FeiShuDocx

doc = FeiShuDocx("https://example.feishu.cn/docx/DocID", readonly=True)
# 直接获取飞书返回的 Markdown 字符串
text = doc.read_markdown(source="official")
# 原样保存官方返回内容，不下载图片
doc.export_markdown("reports/original.md", source="official", download_images=False)
# 优先使用官方内容，并下载图片
path = doc.export_markdown("reports/weekly.md")
print(path.resolve())
```

默认生成 UTF-8 文件 `reports/weekly.md`，并把图片保存到 `reports/images/`。文中的图片通过 `![图片](images/文件名.png)` 引用。移动或分享时请带上同级的 `images/` 目录。已有同名 Markdown 文件会在转换成功后被替换。图片按内容命名，同一次导出中重复出现的素材只下载一次。

开启下载时，工具包还会通过 Docx 接口核对图片块，再使用[下载素材](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/drive-v1/media/download)接口保存图片。需要对应的块读取和素材下载权限，例如 `docx:document:readonly` 和 `docs:document.media:download`。请确保应用可下载目标文档的素材。

| `source` | 读取方式 |
| --- | --- |
| `"auto"`（默认） | 优先用官方 Markdown。读取历史版本、排除页面标题、官方图片引用不完整且需下载、应用缺少整篇读取权限（99991672）或内容超过 10 MB（2889925）时使用文档块转换。目标文档无权访问等错误直接抛出 |
| `"official"` | 只使用官方整篇转换。仅支持当前版本且包含标题。若要求本地图片但引用无法匹配，抛出异常 |
| `"blocks"` | 使用官方块接口读取结构，在本地生成 Markdown。无需 `docs:document.content:read`，需有 Docx 读取权限 |

本地转换默认把非空页面标题作为一级标题，支持嵌套列表、待办、引用、常见行内样式、代码围栏和语言。超过六级的标题统一用六级。表格首行作为表头，合并跨度无法保留。不支持的叶子块及未下载的图片以文字占位。指定历史版本可传 `revision_id`，只取正文可传 `include_title=False`。

## 复制文档并替换模板

先在模板正文写上 `{项目}` 和 `{{total}}`。以下示例每次运行都会新建文件夹和文档副本。只有副本会被替换。

```python
from fastfeishu.core import FeiShuDocx

template = FeiShuDocx("https://example.feishu.cn/docx/TemplateID")
folder = template.drive.create_folder("项目周报")
report = template.copy("支付项目周报", folder_token=folder["token"])
print(report.url)
result = report.replace_placeholder({"项目": "支付", "total": 12})
print(result["replacements"], result["updated_blocks"], result["document_revision_id"])
```

- [复制文件](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/drive-v1/file/copy)需要源文件可复制、目标文件夹可写，以及 `docs:document:copy` 或 `drive:drive` 等对应权限。副本使用传入的标题，有自己的文档 ID。省略目录时会先查询应用根目录。默认检查副本元数据，若飞书提示正在复制，最多重试读取 10 次。传 `wait=False` 可立即返回，此时副本可能暂不可编辑。
- 直接调用 `doc.replace_placeholder(项目="支付", total=12)` 会**修改当前文档**。模板匹配由工具包完成，读取文档块并通过官方[批量更新块](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/document-block/batch_update)写回。需要 Docx 编辑权限。
- 支持 `{key}`、`{{key}}` 和 `{{ key }}`。键可含中文、字母、数字、下划线、点和连字符。值按纯文本写入，未知占位符保留，替换结果不会再次展开。若键名为 `values`，请通过字典传入。
- 覆盖页面标题、各级标题、普通段落、列表、待办、引用和普通表格单元格中的文本。跨样式时采用占位符首字符的样式。不跨段落、@ 提及或公式匹配。跳过代码块及内嵌电子表格。
- 没有变化时不写入。每批最多 200 个块，使用读取时的版本号和后续各批返回的新版本号。遇到并发编辑或其他错误时可能只有部分批次成功，请检查副本后继续。

### 用模板生成带电子表格的周报

在模板正文写入 `{project}` 和 `{owner}`。再添加一个标题“本周进度”，在下面的普通段落中单独写一行 `{progress_table}`。将下面两个链接换成模板文档和可写的目标目录。每次执行都会创建新副本，原模板保持不变。

```python
from fastfeishu.core import FeiShuDocx

template = FeiShuDocx("https://example.feishu.cn/docx/TemplateID")
folder = template.drive.folder("https://example.feishu.cn/drive/folder/FolderID")
report = template.copy("支付项目周报", folder_token=folder.folder_token)
print(report.url)  # 后续步骤失败时，可用此链接检查副本

report.replace_placeholder(project="支付", owner="张三")
sheet = report.create_embedded_sheet(rows=3, columns=2, placeholder="{progress_table}")
sheet.write("A1:B3", [["模块", "通过率"], ["支付", "98%"], ["退款", "95%"]])
print(sheet.read("A1:B3"))
```

如果模板中已经放好了电子表格，省略表格占位符，将创建表格的那一行换成 `sheet = report.get_embedded_sheet(heading="本周进度")`。先确认目标区域再写入，`sheet.write()` 会覆盖该区域的原数据。普通文档表格不能按单元格范围写入。

## 绑定文件夹

使用 [FeiShuFolder](drive.md#绑定文件夹) 固定一个目录，调用 `folder.create_docx("周报")` 创建文档，或用 `template.copy("周报", folder.folder_token)` 将模板复制到该目录。

## 云空间文件夹

从现有文档访问 `doc.drive` 可以复用鉴权和只读设置。目录列表、文件移动和任务状态查询见[云空间与文件夹](drive.md)。

## 内嵌电子表格

新版文档中的[电子表格块](https://open.feishu.cn/document/server-docs/docs/docs/docx-v1/docx-structure)是 Sheet（类型 30），包含工作簿和工作表 ID。普通表格是 Table（类型 31），其单元格由文档块组成，不能按 A1 范围读写。这里的接口仅适用于 Sheet，需要相应的电子表格权限。

```python
from fastfeishu.core import FeiShuDocx

doc = FeiShuDocx("https://example.feishu.cn/docx/DocID")
sheets = doc.list_embedded_sheets()
print(sheets)  # 每项包含 block_id、spreadsheet_token、sheet_id
if sheets:
    sheet = doc.get_embedded_sheet(block_id=sheets[0]["block_id"])
    print(sheet.read("A1:B2"))
    # 确认要覆盖这一范围后再取消注释
    # sheet.write("A1:B2", [["项目", "数量"], ["支付", 12]])
```

`doc.get_embedded_sheet(0)` 按文档中出现的顺序打开第一张电子表格。按标题、索引或块 ID 查找均返回 `FeiShuSheet`，复用文档的应用鉴权和只读设置。可接着使用[读取](reading.md)、[写入](writing.md)或[表格占位符替换](advanced.md)。

要在文档末尾**新增**一张空表，可使用下面两行。创建时行列数各为 1～9，也可传入 `parent_id` 和从 0 开始的插入位置 `index`。

```python
sheet = doc.create_embedded_sheet(rows=2, columns=2)
sheet.write("A1:B2", [["项目", "数量"], ["支付", 12]])
```

### 按所属标题查找电子表格

```python
# 先查看表格目录，无需手工辨认 ID
for item in doc.list_embedded_sheets(include_headings=True):
    title = " / ".join(item["heading_path"]) or "无标题"
    print(title, "第", item["section_index"] + 1, "张表", "全文索引", item["index"])

sheet = doc.get_embedded_sheet(heading="本周进度")
print(sheet.read("A1:C3"))

# 同一标题下的第二张表
sheet = doc.get_embedded_sheet(heading="本周进度", index=1)
# 不同项目有同名小节时，用完整标题路径
sheet = doc.get_embedded_sheet(heading=["项目A", "本周进度"])
```

按文档顺序归类到最近的正文标题（1～9 级），允许标题与表格之间有说明文字。子标题下的表格归子标题，嵌套容器内部的标题不影响外部。标题和路径各级文字去掉首尾空白后精确匹配，路径不含文档页面标题。标题缺失或重名抛出 `ValueError`，指定范围内没有对应表格抛出 `IndexError`。完整路径仍重复或表格没有标题时，可以使用目录中的全文索引。查找标题需要遍历全文确认唯一性，频繁操作同一张表时建议复用返回的对象。

### 按标题或占位符插入

以下两种写法任选一种。每次调用都会新增一张表格。

```python
# 在一至九级标题「本周进度」的正下方插入
sheet = doc.create_embedded_sheet(rows=3, columns=2, after_heading="本周进度")

# 或在模板中预留单独一段 {progress_table}，让表格替换该段
# sheet = doc.create_embedded_sheet(rows=3, columns=2, placeholder="{progress_table}")
sheet.write("A1:B2", [["项目", "进度"], ["支付", "85%"]])
```

- `index`、`after_heading`、`placeholder` 三选一。默认搜索文档顶层，传入 `parent_id` 后仅搜索该父块的直接子块。标题匹配不含页面标题。
- 去掉首尾空白后精确匹配。匹配不到或存在多个匹配时不会写入。占位符请连同原有花括号一起传入，如 `{key}` 或 `{{key}}`。它需要独占一个没有子块的普通文字段落。允许文字有多种样式。
- 工具包先插入新表，再核对版本和位置，最后移除占位符。这些操作不具备事务性。若提示表格已插入，请先检查文档，避免重复创建。使用模板时请保留该占位符，不要提前用 `replace_placeholder()` 替换它。

## 指定新文档所在文件夹

`FeiShuDocx.create()` 默认在应用根目录创建文档。打开云盘文件夹，可以直接把 `https://example.feishu.cn/drive/folder/fldcnExample?from=share` 或其中的 `fldcnExample` 作为 `folder_token` 传入。

```python
report = FeiShuDocx.create("本周进度", folder_token="fldcnExample")
print(report.document_id)
```

工具包使用应用身份 `tenant_access_token`。根据[创建文档接口](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/document/create)，此时只能指定该应用创建的文件夹。知识库的 `/wiki/` 节点 ID 不能作为云盘文件夹 token。

## 设置文档标题

飞书将页面顶部的标题保存在 [Page 根块](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/faq)中。Markdown 的 `# 标题` 默认会写成正文一级标题。已有文档只需补标题时，直接调用 `set_title()`，无需再次上传正文。

```python
doc = FeiShuDocx("https://example.feishu.cn/docx/DocID")
doc.set_title("本周进度")
```

新写入内容时可任选一种方式。下面的两行分别演示独立的写入操作，均会覆盖原正文。

```python
doc.write_markdown("# 本周进度\n\n## 测试结果\n\n通过", title_from_heading=True)
doc.write_markdown("## 测试结果\n\n通过", title="本周进度")
```

- 默认保留原文档标题。指定任一标题选项会覆盖原标题。
- `title_from_heading=True` 要求首块是一级标题。该标题只用于页面名称，不会重复写入正文，原有子块会保留。若输入只有这一个标题，则只修改页面标题，保留原正文。
- `title="..."` 会保留 Markdown 中的全部正文标题。两个选项互斥。
- 正文和图片成功写入后再更新标题。若更新失败，请检查文档。覆盖模式下此时尚未删除旧正文。

## 把表格摘要写进新文档

```python
from fastfeishu.core import FeiShuDocx, FeiShuSheet

sheet = FeiShuSheet("https://example.feishu.cn/sheets/SheetID?sheet=Tab1", readonly=True)
rows = sheet.read("A2:B6")

report = FeiShuDocx.create("本周进度", client=sheet.raw_request)
print(report.document_id)
blocks = [report.text_block("任务进展", heading=1)]
blocks.extend(report.text_block(f"{name}：{status}") for name, status in rows)
result = report.create_blocks(blocks)
print(result["document_revision_id"])
```

[创建文档](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/document/create)默认使用应用根目录。传入 `folder_token` 时请使用该应用创建的文件夹。创建方法返回可直接写入的实例。

## 追加和修改段落

```python
doc = FeiShuDocx("DocID")  # 默认 readonly=False
paragraph = doc.append_text("待确认")
doc.update_text(paragraph["block_id"], "已确认")
```

`append_text()` 每次追加一个块，返回新块字典。传 `heading=1` 到 `9` 可追加对应级别的标题。`update_text()` 会替换该块内所有行内元素，包括原有的链接、样式和提及。需要保留这些信息时，用 `get_block()` 读取并编辑原有元素，再通过 `update_block()` 提交。

## 写入 Markdown

**默认行为已从追加改为覆盖**。已有脚本若需要保留原文，请显式传入 `mode="append"`。两种模式都在同一篇文档上操作，文档 ID、链接和默认标题不变。

| 调用 | 效果 |
| --- | --- |
| `doc.write_markdown(text)` | 默认使用 `mode="overwrite"`，用新内容替换全部正文 |
| `doc.write_markdown(text, mode="append")` | 保留原正文，追加到末尾 |
| `doc.write_markdown(text, mode="append", index=0)` | 插到正文开头，保留原正文 |
| `doc.write_markdown(text, parent_id=block_id)` | 只替换指定父块下的内容，保留父块本身和其他区域 |

覆盖模式不接受自定义插入位置。空白 Markdown 会在本地报错。单独修改标题请用 `set_title()`。

应用需要有目标文档的编辑权限，并开通文档读写权限（例如 `docx:document`）和[文本内容转换为云文档块](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/document/convert)权限 `docx:document.block:convert`。覆盖模式会读取文档版本和父块信息。

````python
from fastfeishu.core import FeiShuDocx

doc = FeiShuDocx("https://example.feishu.cn/docx/DocID")
markdown = """# 回归测试

- 确认登录流程
- 检查导出文件

| 模块 | 结果 |
| --- | --- |
| 登录 | 通过 |
| 导出 | 待复测 |

```python
print("测试结束")
```
"""
result = doc.write_markdown(markdown)
print(result["document_revision_id"])
````

`write_markdown()` 将原文交给飞书转换，再通过[创建嵌套块](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/document-block-descendant/create)写入标题、列表、表格、代码块等内容。覆盖时先写入新内容、填充图片、更新可选标题，再核对版本和直接子块 ID，最后[删除原来的正文块](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/document-block-children/batch_delete)。原正文块的 ID 会改变，指向旧块的锚点可能失效。

覆盖分多次请求执行。版本或块顺序发生变化时会停止删除。若中途报错，新旧正文可能同时存在，请先检查文档再决定如何处理。需要限定写入版本时可传 `revision_id`。返回值保留新块的 ID 映射，`document_revision_id` 是最后一次写入的版本号。

一次最多写入 1000 个块，包含表格单元格及其内部段落。超限会在编辑前报错。按章节分段时，第一段覆盖，后续各段追加。

```python
for i, chapter in enumerate(chapters):
    doc.write_markdown(chapter, mode="overwrite" if i == 0 else "append")
```

### 自动上传图片

`write_markdown()` 默认把 `![说明](地址)` 中的图片上传到对应的飞书图片块。同一张图出现多次时只读取一次，每个位置独立上传。除上面的文档和转换权限外，应用还需有[上传素材](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/drive-v1/media/upload_all)权限，例如 `docs:document.media:upload`。

```python
from pathlib import Path
from fastfeishu.core import FeiShuDocx

doc = FeiShuDocx("https://example.feishu.cn/docx/DocID")
markdown = """## 回归结果

![本地截图](<images/登录 结果.png>)

## 项目标识

![网络图片](https://sf3-scmcdn-cn.feishucdn.com/obj/feishu-static/lark/open/website/share-logo.png)
"""
doc.write_markdown(markdown, image_base_dir=Path("reports"))
```

如果图片和 Markdown 文件放在一起，传入文件所在目录即可。

```python
report = Path("reports/weekly.md")
doc.write_markdown(report.read_text(encoding="utf-8"), image_base_dir=report.parent)
```

- 本地路径默认相对当前工作目录解析。相对路径、绝对路径和 `file://` 路径都必须位于 `image_base_dir` 目录内。路径含空格时用尖括号包起来。
- 网络图片使用可直接下载的公网 HTTP(S) 链接。下载时不携带飞书凭证或浏览器 Cookie，每次跳转都会重新检查地址。
- 单张图片最大 20 MB。按文件头识别 PNG、JPEG、GIF、WebP 和 BMP。实际显示效果由飞书决定。
- 仅为可信的 Markdown 开启自动上传。传入 `upload_images=False` 可禁用本地读取、网络下载和图片上传，原文仍会交给飞书转换。
- 图片读取、下载或来源校验失败时不会插入正文。飞书要求先创建图片块才能上传素材，若此后上传或替换失败，异常会提示正文已写入。请先检查目标文档，避免重复追加。

## 批量和嵌套操作

文档中的普通表格是 `Table` 块（31），包含 `TableCell` 块（32），单元格内还可以有段落、列表等子块。嵌入的电子表格是 `Sheet` 块（30），有独立的电子表格 token 和工作表 ID。前者按文档块编辑，后者通过电子表格接口按范围读写。

以下方法沿用飞书的[块数据结构](https://open.feishu.cn/document/ukTMukTMukTM/uUDN04SN0QjL1QDN/document-docx/docx-v1/data-structure/block)，返回响应的 `data` 字典。插入时默认在根块末尾追加，传 `parent_id` 可指定父块，`index=0` 表示开头，`index=-1` 表示末尾。

| 方法 | 用法 |
| --- | --- |
| `create_blocks(children)` | 一次插入 1～50 个同级块，返回的 `children` 包含新块 ID |
| `create_descendants(children_id, descendants)` | 一次插入最多 1000 个嵌套块。首个参数只列第一层临时 ID，第二个参数包含所有块 |
| `update_block(block_id, changes)` | 提交单块更新请求体，如 `{"update_text_elements": {"elements": [...]}}` |
| `batch_update_blocks(requests)` | 一次更新 1～200 个不同的块，每项需带 `block_id` 和更新字段 |
| `delete_blocks(start_index, end_index)` | 按直接子块索引删除左闭右开区间，可传 `parent_id` |

```python
result = doc.create_descendants(
    ["section"],
    [
        {**doc.text_block("下周计划", heading=2), "block_id": "section", "children": ["task"]},
        {**doc.text_block("整理反馈"), "block_id": "task"},
    ],
)
print(result["block_id_relations"])  # 临时 ID 和实际块 ID 的对应关系
```

## 按位置删除与并发编辑

删除使用从 0 开始的直接子块索引。多人协作时，先固定版本并核对要删除的块 ID，避免位置变化后误删。下面的函数只删除根块下匹配到的一个直接子块。

```python
def delete_top_level_block(doc, block_id):
    revision = doc.get_metadata()["revision_id"]
    for index, block in enumerate(doc.iter_children(revision_id=revision)):
        if block["block_id"] == block_id:
            return doc.delete_blocks(index, index + 1, revision_id=revision)
    raise ValueError("没有找到对应的顶层块")
```

所有块写入方法都支持 `revision_id` 和 `client_token`。默认使用最新版本，每次写入自动生成 UUID。应用令牌失效时自动刷新并重试一次，沿用同一 `client_token`。业务方自行重试同一次写入时也可显式传入相同的 UUID。版本冲突时应重新获取并核对内容。

`readonly=True` 会在本地阻止实例写入并抛出 `FeiShuException`。飞书返回的业务错误通过 `FeiShuRequestException.code` 读取，详见[异常处理](api-reference.md)。
