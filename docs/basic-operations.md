# 基础操作总览

首次使用先[安装并设置凭证](getting-started.md)。以下类都从 `fastfeishu.core` 导入。只想查看内容时，可给文档、表格和目录实例传入 `readonly=True`。

## 按操作对象选择入口

| 操作对象 | Python 入口 | 常用操作 |
| --- | --- | --- |
| 新版文档 | `FeiShuDocx(link)` | [读取正文与文档块](docx.md#读取文档)、[设置页面标题](docx.md#设置文档标题)、[复制与模板替换](docx.md#复制文档并替换模板) |
| 单个文件夹 | `FeiShuFolder(link)` | [列出文件、创建子目录和新文档](drive.md#绑定文件夹) |
| 云空间 | `FeiShuDrive()` | [复制或移动文件](drive.md#复制与移动文件)、[查询异步任务](drive.md#查询异步任务) |
| 独立电子表格 | `FeiShuSheet(link)` | [读数据](reading.md)、[写数据](writing.md)、[管理工作表](sheet-management.md) |
| 文档内嵌电子表格 | `doc.get_embedded_sheet(heading="本周进度")` | [按标题或路径查找](docx.md#按所属标题查找电子表格)、[按标题或占位符创建](docx.md#按标题或占位符插入) |
| 机器人消息 | `FeiShuMessage()` | [发送文本、富文本和卡片](message.md) |

## 按任务查找示例

- **从模板生成周报**。先[复制模板并填入文字和电子表格](docx.md#用模板生成带电子表格的周报)。对原文档直接调用 `replace_placeholder()` 会修改原文。
- **上传 Markdown 和图片**。[写入 Markdown](docx.md#写入-markdown) 默认覆盖正文，保留原链接。如需追加，显式传入 `mode="append"`。本地图片目录见[自动上传图片](docx.md#自动上传图片)。
- **下载文档**。[Markdown 导出](docx.md#读取和导出-markdown) 默认保存相对路径图片。Word、PDF、Excel 和 CSV 使用[异步导出](EXPORT_GUIDE.md)。
- **编辑文档表格**。普通表格使用[文档块](docx.md#批量和嵌套操作)，嵌入的 Sheet 可以[按 A1 范围读写](docx.md#内嵌电子表格)。

## 电子表格操作

| 文档 | 内容 |
| --- | --- |
| [读取数据](reading.md) | 单元格 / 范围 / 行 / 列读取、流式遍历、读取图片 |
| [写入数据](writing.md) | 范围写入、批量写入、按列名写入、悬挂表头写入、写入图片 |
| [删除数据](deleting.md) | 删除行列、插入列 |
| [行列追加](rows-and-columns.md) | 在末尾追加行 / 列 |
| [合并 / 拆分 / 查找 / 替换](cell-operations.md) | 单元格合并拆分、范围内查找与替换 |
| [样式设置](styling.md) | 单个 / 批量设置单元格样式，含完整样式参数表 |
| [高级操作](advanced.md) | 占位符替换、Sheet 属性配置 |

相关文档：[单元格类型](cell-types.md) · [批量处理工具](batch-utils.md) ·
[Sheet 管理](sheet-management.md) · [API 参考](api-reference.md)
