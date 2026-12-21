# API 参考与异常处理

## 构造参数

用 `FeiShuSheet(link, readonly=False, app_id=None, app_secret=None, *, client=None)` 打开工作表。传入 `client` 可复用鉴权，此时请省略应用凭证。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `link` | str | 必填 | 飞书表格链接 |
| `readonly` | bool | `False` | 只读模式，为 True 时禁止一切写操作 |
| `app_id` | str | `None` | 应用 ID，不传则读环境变量 `FS_APP_ID` |
| `app_secret` | str | `None` | 应用密钥，不传则读环境变量 `FS_APP_SECRET` |

`FeiShuMessage(app_id=None, app_secret=None)`：消息发送器，凭证规则同上，详见[消息发送](message.md)。

## FeiShuDocx 主要方法

用 `FeiShuDocx(link, readonly=False, app_id=None, app_secret=None, *, client=None)` 打开新版文档。支持文档 ID、`/docx/` 链接和指向新版文档的 `/wiki/` 链接。凭证规则与表格相同。

- `FeiShuDocx.create(title, folder_token=None)` 创建文档并返回实例。打开或创建文档时都可以传 `client=sheet.raw_request` 复用表格的应用凭证，无需再传 `app_id` 或 `app_secret`。
- `copy(title, folder_token="", *, wait=True)` 复制文档并返回新的 `FeiShuDocx`，用 `.url` 查看链接。`move_to(folder_token)` 移动当前文档。
- `replace_placeholder(values=None, **kwargs)` [替换当前文档占位符](docx.md#复制文档并替换模板)，返回替换次数、更新块数和版本号。
- `list_embedded_sheets(*, include_headings=False)` 默认返回块 ID、工作簿 token 和工作表 ID。传入 `True` 可额外列出标题路径和索引。`get_embedded_sheet(index=0, *, block_id=None, heading=None)` 支持按[所属标题或完整路径](docx.md#按所属标题查找电子表格)打开工作表，`create_embedded_sheet(rows=3, columns=3, *, parent_id=None, index=-1, after_heading=None, placeholder=None)` 插入新表，二者均返回 [FeiShuSheet](docx.md#内嵌电子表格)。
- `document_id`、`url`、`drive` 分别获取文档 ID、链接和云空间客户端。`is_readonly()` 返回当前实例的只读设置。
- `get_metadata()` 和 `read_text()` 分别返回文档信息和纯文本。
- `read_markdown(*, include_title=True, revision_id=-1, image_base_dir=None, source="auto")` 优先使用飞书整篇 Markdown 接口，返回字符串。指定目录时同时下载图片。
- `export_markdown(output_path, *, download_images=True, include_title=True, revision_id=-1, source="auto")` 保存 Markdown 文件并返回 `Path`，默认使用同级 `images/` 下的相对路径。两个方法都支持 `source="official"` 强制官方整篇转换和 `source="blocks"` 按块转换。
- `set_title(title, *, revision_id=-1, client_token=None)` 单独更新文档标题，保留正文。
- `iter_blocks()`、`iter_children()` 自动分页，`get_block(block_id)` 读取单个块。
- `text_block()` 构造段落或标题，`append_text()` 追加文本，`update_text()` 替换块内文本。
- `write_markdown(markdown, *, mode="overwrite", parent_id=None, index=-1, revision_id=-1, client_token=None, image_base_dir=None, upload_images=True, title=None, title_from_heading=False)` [默认覆盖正文](docx.md#写入-markdown)，保留文档链接和标题。使用 `mode="append"` 追加或按 `index` 插入。传入 `parent_id` 时只处理指定父块下的内容。
- `create_blocks()`、`create_descendants()`、`update_block()`、`batch_update_blocks()`、`delete_blocks()` 返回飞书响应中的 `data` 字典。

权限、参数、返回值及示例见[新版文档](docx.md)。

## FeiShuFolder 主要方法

通过 `FeiShuFolder(link, readonly=False, app_id=None, app_secret=None, *, client=None)` 或 `drive.folder(link)` [绑定文件夹](drive.md#绑定文件夹)。使用 `folder_token` 读取目录 token，使用 `iter_files(page_size=100)`、`list_files()`、`list_folders()` 查看直接子项。`create_folder(name)` 返回子目录实例，`create_docx(title)` 返回文档实例。

## FeiShuDrive 主要方法

通过 `doc.drive` 或 `FeiShuDrive(app_id=None, app_secret=None, *, client=None, readonly=False)` 操作[云空间文件夹](drive.md#跨目录管理)。文件夹参数接受 token 或完整链接。

- `get_root_folder()`、`iter_files()`、`list_files()`、`list_folders()` 查看根目录或指定文件夹内容。
- `create_folder(name, folder_token="")` 创建文件夹。
- `copy_file(file_token, name, folder_token="", *, file_type="docx")` 返回副本信息。`move_file(file_token, folder_token, *, file_type="docx")` 移动文件。
- `move_folder(folder, folder_token)` 和 `delete_folder(folder)` 提交异步任务，使用 `get_task_status(task_id)` 查询。

## FeiShuSheet 主要方法

**读取方法**:
- `read(sheet_range)` - 读取范围
- `read_raw(sheet_range)` - 读取原始数据（含公式）
- `read_human(sheet_range)` - 人类可读方式读取
- `read_images(sheet_range)` - 读取图片
- `read_column(column_name)` - 读取指定列（返回一维数组）
- `read_image_column(column_name, start_row=2, end_row=None)` - 读取图片列（返回二进制数据列表）
- `read_row(row_number, full_row=False, read_method=None)` - 读取指定行（返回字典）
- `read_rows(row_numbers, full_row=False, read_method=None)` - 批量读取指定多行的数据（返回字典）
- `read_batch(ranges)` - 批量读取多个范围
- `iterrows(start_row=2, end_row=None, batch_size=500, return_type=dict, columns=None, read_method=None)` - 流式迭代
- `get_title()` - 获取标题
- `get_header()` - 获取表头
- `get_sheet_info()` - 获取当前 Sheet 信息
- `get_sheets_info()` - 获取所有 Sheet 信息
- `get_workbook_title()` - 获取工作簿标题

**写入方法**:
- `write(sheet_range, data_list, skip_none=False, partition_strategy='auto')` - 写入范围
- `write_batch(value_ranges, skip_none=False, partition_strategy='auto')` - 批量写入多个范围
- `write_row(data, write_row=2, skip_none=True, partition_strategy='auto')` - 写入行
- `write_column(column_name, data_list, start_row=2, skip_none=False, partition_strategy='auto')` - 写入列
- `write_row_by_hang_header(hang_header_range, data, write_row=2, skip_none=True, partition_strategy='auto')` - 悬挂表头写入
- `append_to_column(column_name, data_list, skip_none=False, partition_strategy='auto')` - 追加写入列数据
- `write_image(cell, image, image_name="cell.png")` - 写入图片
- `append(sheet_range, data_list)` - 追加数据
- `insert(sheet_range, data_list)` - 插入数据（在指定位置上方插入新行）

**删除/插入方法**:
- `delete_series(start_index, end_index)` - 删除行列
- `delete_series_by_index(start_index, end_index)` - 按索引删除
- `delete_columns_by_name(start_col_name, end_col_name)` - 按列名删除
- `insert_column_to_right(column_letter, insert_number=1, inherit_style=True)` - 右侧插入列
- `insert_column_to_left(column_letter, insert_number=1, inherit_style=True)` - 左侧插入列
- `insert_series(start_index, end_index, major_dimension, inherit_style)` - 插入行列
- `append_series(add_count, major_dimension)` - 在末尾追加行列

**单元格操作**:
- `merge_cells(sheet_range, merge_type='MERGE_ALL')` - 合并单元格（MERGE_ALL / MERGE_ROWS / MERGE_COLUMNS，单次 ≤ 5000 行 × 100 列）
- `unmerge_cells(sheet_range)` - 拆分单元格
- `find(find, condition)` - 查找单元格，返回 `matched_cells` / `matched_formula_cells` / `rows_count`
- `replace(find, replacement, condition)` - 替换单元格，返回结构同 `find`（单次 ≤ 5000 个单元格，20 次/分钟）

**高级方法**:
- `get_index_by_col_name(col_name)` - 根据列名获取索引
- `get_letter_by_col_name(col_name)` - 根据列名获取字母
- `check_columns_exist(col_names)` - 检测列是否存在（返回字典）
- `has_columns(col_names)` - 检测所有列是否都存在（返回布尔值）

**图片方法**:
- `download_image_to_path(file_token, save_path)` - 下载到路径
- `download_image_bytes(file_token)` - 下载为字节
- `download_image_stream(file_token)` - 下载为流
- `download_image_base64(file_token, compress=None)` - 下载为Base64

**Sheet管理**:
- `create_sheet(title, index=0)` - 创建新Sheet
- `copy(title)` - 复制当前Sheet
- `update_sheet_properties(properties)` - 更新Sheet属性
- `set_style(sheet_range, style)` - 设置单个范围的样式
- `set_styles(data)` - 批量设置多个范围的样式

**鉴权**（通过 `s.raw_request` 访问）:
- `refresh_tenant_token()` - 手动重新获取 tenant_access_token（日常无需调用，token 失效会自动刷新重试）

**消息发送**（`from fastfeishu.core import FeiShuMessage`）:
- `FeiShuMessage(app_id=None, app_secret=None)` - 消息发送器
- `send(receive_id, msg_type, content, receive_id_type='open_id', uuid=None)` - 通用发送
- `send_text(receive_id, text, receive_id_type='open_id', uuid=None)` - 发送纯文本
- `send_post(receive_id, title, lines, receive_id_type='open_id', uuid=None)` - 发送富文本

**属性**:
- `header` - 表头列表
- `link` - 当前链接
- `sheet_token` - Sheet Token
- `sheet_id` - Sheet ID
- `raw_request` - 原始请求对象（FeiShuRequest）

---

## 写入值的转换规则

`write` / `write_batch` / `append` / `insert` 四个写入接口共用同一套值转换逻辑，
调用方传入的数据按下表转换后再发给飞书：

| 传入值 | 转换结果 |
| --- | --- |
| 单元格类型对象（`TextLink`、`Formula` 等） | 转为该类型的 JSON 结构 |
| `list` / `tuple` | 转为飞书**多内容单元格**（分段数组），详见[单元格类型](cell-types.md#2-一个单元格里放多个内容) |
| `None` | 原样（`null`） |
| 数字 / 布尔 | 原样；布尔会转成 `"True"` / `"False"` 字符串 |
| `NaN` | `None` |
| 以 `=` 开头的字符串 | 公式 |
| `datetime` / `Decimal` | 字符串 |
| 其他对象 | JSON 序列化字符串 |

> **嵌套层级**：写入接口接受二维数组，**第二层是列**。
> 要让「一个单元格里放多个内容」，需要写成 `[[[内容1, 内容2]]]`（第三层才是这一格里的多个内容）。
> 写成 `[[内容1, 内容2]]` 会被理解成「一行两列」，每个内容各占一格。
> 如果你只有一个 list 变量，最省事的写法就是 `[[urls]]`。

---

## 异常处理

```python
from fastfeishu.exceptions import FeiShuException, FeiShuRequestException, FeiShuColumnNotExist

try:
    s = FeiShuSheet('飞书链接')
    # 操作代码
except FeiShuColumnNotExist as e:
    print(f"列不存在: {e}")
except FeiShuRequestException as e:
    print(f"请求异常: {e}")  # e.code 可拿到业务错误码（HTTP 错误但响应体非 JSON 时为 None）
except FeiShuException as e:
    print(f"飞书异常: {e}")
```

### tenant_access_token 自动刷新

`tenant_access_token` 有效期约 2 小时，过期后调用接口会返回 token 失效错误码。
fastfeishu 在 request 层统一处理：当响应命中以下飞书通用错误码时，**自动重新获取
token 并重试一次**（只重试一次，避免无限循环），对调用方完全透明：

| 错误码 | 含义 |
|--------|------|
| `99991663` | tenant_access_token 过期/无效（主码） |
| `99991665` | invalid tenant code |
| `4001` | Invalid token, please refresh |
| `20013` | tenant access token invalid |
| `20005` | invalid access_token |

如果你希望主动控制（例如长时间运行的任务前预刷新），可调用手动刷新方法：

```python
from fastfeishu.core import FeiShuSheet

s = FeiShuSheet('飞书链接')
s.raw_request.refresh_tenant_token()   # 手动重新获取 tenant_access_token
```

> 自动重试通过统一 HTTP 入口 `_do_request` 实现，所有读写/下载方法均受益；
> 二进制流式下载（图片、导出文件）在 token 失效时同样会刷新重试，且不会消耗响应流。
>
> **线程安全**：多线程共享同一个 `FeiShuSheet` 实例时，若并发命中 token 失效，
> 内部用锁 + 代际计数器去重，只刷新一次，其余线程直接复用新 token，避免重复刷新。

### 自定义触发刷新的错误码

触发自动刷新的错误码集合定义在 `fastfeishu.core.request.TENANT_TOKEN_EXPIRED_CODES`（默认为上表 5 个码）。
**无需改源码**，运行时重新赋值即可对后续所有请求立即生效（`_do_request` 每次都查模块全局对象）：

```python
import fastfeishu.core.request as ff_req

# 增加一个码（frozenset | 返回新集合）
ff_req.TENANT_TOKEN_EXPIRED_CODES = ff_req.TENANT_TOKEN_EXPIRED_CODES | {91402}

# 移除一个码
ff_req.TENANT_TOKEN_EXPIRED_CODES = ff_req.TENANT_TOKEN_EXPIRED_CODES - {4001}

# 完全自定义
ff_req.TENANT_TOKEN_EXPIRED_CODES = frozenset({99991663})
```

> 这段代码只需在创建 `FeiShuSheet` 之前执行一次即可，整个进程内的请求都会用新集合。
> `frozenset` 是不可变类型，必须整体重新赋值，不能 `.add()`。

---
