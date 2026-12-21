# 项目架构

电子表格、新版文档和云空间分别提供用户接口，共用鉴权和 HTTP 请求逻辑。默认每个客户端独立维护凭证和刷新锁。通过文档打开云空间、文档副本或内嵌工作表时会复用同一客户端的凭证和刷新锁。

```
FeiShuSheet                   FeiShuDocx      FeiShuFolder
    ↓                             │                 ↓
FeiShuSheetOperations             │            FeiShuDrive
    ↓                             │                 │
FeiShuRequest                     │                 │
    └────── 继承 ──→ FeiShuClient ←┴────── 组合 ─────┘
                        ↓
                 飞书开放平台 API
```

`FeiShuRequest` 保留原来的导入路径和构造方式，负责解析表格链接、选择工作表和调用表格端点。`FeiShuDocx` 只绑定文档 ID，操作块时默认使用文档 ID 作为根块 ID。消息发送器 `FeiShuMessage` 仍独立工作。

底层支撑：

```
fastfeishu/helpers.py           纯工具函数（零依赖）
   ↑
fastfeishu/models/              数据模型（CellStyle / type / SheetProperties）
   ↑
fastfeishu/core/                核心实现
   ↑
fastfeishu/utils/               高级工具（FeiShuUtil / common / export_util）
```

**硬性规则**：`helpers.py` 不导入任何项目内模块；低层不导入高层。

## 模块职责

| 模块 | 职责 |
| --- | --- |
| `helpers.py` | 行列号互转、范围解析、空值判断、Base64 图片转换。**零依赖** |
| `core/client.py` | `FeiShuClient` 处理鉴权、并发刷新、HTTP 请求和业务错误 |
| `core/docx.py` | `FeiShuDocx` 解析文档与知识库链接，封装文档读写、块分页及编辑 |
| `core/folder.py` | `FeiShuFolder` 绑定一个目录，委托 Drive 列举和创建子目录、委托 Docx 创建文档 |
| `core/drive.py` | `FeiShuDrive` 封装文件夹与文件管理、异步任务查询 |
| `core/_docx_template.py` | 识别富文本中的占位符，生成批量更新请求 |
| `core/_docx_images.py` | 上传 Markdown 图片到对应块，下载图片并生成本地相对路径 |
| `core/_docx_markdown.py` | 需要历史版本、排除标题或补全图片时，按块树生成 Markdown。整篇读取优先使用飞书 `docs/v1/content` |
| `core/message.py` | `FeiShuMessage` 发送机器人消息 |
| `core/interface.py` | `FeiShuInterface` 约束电子表格操作 |
| `core/operations.py` | 参数校验、只读拦截、表头缓存、样式与分区写入实现 |
| `core/request.py` | 表格链接解析、工作表定位、表格与导出请求 |
| `core/sheet.py` | 列名映射、按行/按列读写、批量与流式读取等用户友好接口 |
| `models/type.py` | 单元格类型体系：`PlainText` / `Number` / `DateValue` / `TextLink` / `Email` / `Formula` / `RichText` / `MentionUser` / `MultipleValue` 等，以及 `StyleDirector` 预设样式与 `CellTypeConverter` 自动类型转换 |
| `models/cell_style.py` | `CellStyle`、`Font`、`StyleRangeData`（Builder 模式） |
| `models/sheet_properties.py` | `SheetProperties`、`Protect`（Builder 模式） |
| `models/feishu_var.py` | `FeishuVariable` 描述符：属性类型校验与只读保护 |
| `models/export_task.py` | 导出任务请求/结果数据模型 |
| `models/find_condition.py` | `FindCondition`：查找 / 替换单元格的条件模型 |
| `utils/feishu_util.py` | `FeiShuUtil`：跨 Sheet 批量搬运、`replace_placeholder` 类型保持替换 |
| `utils/partition_grid.py` | 稀疏网格智能分区（`horizontal` / `vertical` / `auto`） |
| `utils/common.py` | `batch_download_images` / `sync_batch_download_images` / `sample_from_array` |
| `utils/export_util.py` | 文档导出任务封装（`FeiShuExportUtil`、`export_document`） |
| `configs/settings.py` | 配置加载单例 `get_feishu_property()` |
| `configs/properties.yaml` | 全部 API 端点与占位符模板 |

## 设计模式

- **Builder**：`SheetProperties.Builder()`、`CellStyle.Builder()`、`Font.Builder()`
- **Descriptor**：`FeishuVariable` 负责只读校验与类型检查
- **ABC / Protocol**：`FeiShuInterface` 约束实现
- **Singleton**：`get_feishu_property()` 线程安全配置单例
- **Lazy Evaluation**：`_header` 表头缓存，仅在首次访问时请求
- **Strategy**：`partition_grid(grid, strategy)` 三种分区策略

## 关键实现细节

1. **只读模式**由表格操作层和文档写入入口各自校验。设置 `readonly=True` 可在发出编辑请求之前拦截写操作。
2. **表头缓存**：第 1 行固定视为表头，`get_header()` 首次读取后缓存。
3. **智能分区**：`skip_none=True` 时把稀疏数据拆成最少矩形区域，减少 API 调用次数。
4. **token 自动刷新**由 `client.py` 处理。识别到 token 失效错误码时加锁刷新并重试一次。文档块写入重试沿用首次生成的 `client_token`。
5. **核心依赖**包括 `requests / urllib3 / PyYAML / yarl / pydantic_settings / python-dotenv`。`Pillow`（`[image]`）与 `aiohttp`（`[download]`）为可选依赖。

## 相关文档

- [快速上手](getting-started.md)
- [基础操作总览](basic-operations.md)
- [新版文档](docx.md)
- [云空间与文件夹](drive.md)
- [读取数据](reading.md) · [写入数据](writing.md) · [删除数据](deleting.md)
- [合并 / 查找 / 替换](cell-operations.md) · [样式设置](styling.md)
- [单元格类型](cell-types.md)
- [API 参考与异常处理](api-reference.md)
- [开发者贡献指南](CONTRIBUTING.md)
