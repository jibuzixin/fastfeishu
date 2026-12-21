<div align="center">

<img src="assets/logo.svg" alt="fastfeishu logo" width="96" height="96">

# fastfeishu

**用 Python 管理飞书云空间、读写电子表格和新版文档，发送机器人消息。**

[![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-00C853)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-在线阅读-2F6FEB)](https://jibuzixin.github.io/fastfeishu/)
[![Tests](https://img.shields.io/badge/tests-pytest-3776AB?logo=pytest&logoColor=white)](https://github.com/jibuzixin/fastfeishu/actions)

[快速开始](#-30-秒快速开始) · [文档](#-文档) · [架构](docs/ARCHITECTURE.md) · [贡献](docs/CONTRIBUTING.md) · [许可证](LICENSE)

</div>

---

## ✨ 特性

| 能力 | 说明 |
| --- | --- |
| 📝 新版文档 | 读写文档块、双向转换 Markdown、自动上传与下载图片、解析知识库链接 |
| 📁 云空间 | 绑定文件夹、分页浏览、复制与移动文件、查询异步任务 |
| 📋 模板报告 | 复制模板、替换文字占位符、按标题或占位符插入内嵌电子表格 |
| 📖 列名映射 | 直接用列名读写，自动完成列号换算，列不存在自动创建 |
| ⚡ 批量与流式 | 批量范围读写、流式迭代整表、`iterrows(columns=...)` 按需取列 |
| 🧩 智能分区 | 稀疏数据自动拆分为最少矩形区域，显著减少 API 调用 |
| 🎨 单元格类型 | 富文本、链接、邮箱、公式、`@人`、`@文档`、下拉、日期、样式 |
| 🔗 单元格操作 | 合并 / 拆分单元格、范围内查找与替换 |
| 🖼️ 图片处理 | 按路径 / 字节 / 流 / Base64 写入，四种方式下载 |
| 🧰 批处理工具 | 跨 Sheet 搬运、类型保持的占位符替换、异步批量下载、随机抽样 |
| 🔐 稳定鉴权 | `tenant_access_token` 缓存 + 并发安全自动刷新重试，凭证可按实例指定 |
| 🪶 依赖轻量 | 核心依赖约 4MB，Pillow / aiohttp 按需安装 |

## 🚀 30 秒快速开始

```bash
# 在项目根目录安装当前代码，推荐 Python 3.11
python -m pip install .
```

```python
from fastfeishu.core import FeiShuDocx, FeiShuSheet

doc = FeiShuDocx('https://xxx.feishu.cn/docx/xxxx', readonly=True)
print(doc.read_text())

s = FeiShuSheet('https://xxx.feishu.cn/sheets/xxxx', readonly=True)

# 读取
print(s.read('A1:C10'))
for row in s.iterrows(start_row=2, columns=['CaseID', 'query']):
    print(row['CaseID'], row['query'])

# 写入示例（先用 readonly=False 打开表格）
# s.write_row([{'CaseID': 1, 'query': '你好'}], write_row=2, skip_none=True)
```

运行前设置应用凭证。如果使用 `.env`，在脚本开头调用 `from dotenv import load_dotenv` 和 `load_dotenv()`。

```bash
export FS_APP_ID='cli_xxxxxxxx'
export FS_APP_SECRET='xxxxxxxx'
```

> 完整安装选项、目录结构与进阶示例见 **[快速上手](docs/getting-started.md)**。

> **Markdown 写入默认行为已变更**。`doc.write_markdown(text)` 会覆盖原文档正文，保留文档链接和标题。要保留正文并在末尾添加内容，请使用 `doc.write_markdown(text, mode="append")`。详见[写入 Markdown](docs/docx.md#写入-markdown)。

## 📖 文档

在线阅读：**<https://jibuzixin.github.io/fastfeishu/>**

### 使用

| 文档 | 内容 |
| --- | --- |
| [快速上手](docs/getting-started.md) | 安装、可选依赖、环境变量、目录结构 |
| [基础操作总览](docs/basic-operations.md) | 各场景文档索引 |
| [新版文档](docs/docx.md) | 文档创建与复制、文件夹、模板替换、内嵌电子表格、Markdown 导入导出及图片处理 |
| [云空间与文件夹](docs/drive.md) | 绑定目录、创建子目录、管理文件和查询异步任务 |
| [周报示例](docs/docx.md#用模板生成带电子表格的周报) | 复制模板、填充变量、写入电子表格 |
| [读取数据](docs/reading.md) | 单元格 / 范围 / 行 / 列读取、流式遍历、读取图片 |
| [写入数据](docs/writing.md) | 范围 / 批量 / 按列名 / 悬挂表头写入、写入图片 |
| [删除数据](docs/deleting.md) | 删除行列、插入列 |
| [行列追加](docs/rows-and-columns.md) | 在末尾追加行 / 列 |
| [合并 / 查找 / 替换](docs/cell-operations.md) | 单元格合并拆分、范围内查找与替换 |
| [样式设置](docs/styling.md) | 单个 / 批量设置单元格样式，含完整样式参数表 |
| [高级操作](docs/advanced.md) | 占位符替换、Sheet 属性配置 |
| [单元格类型](docs/cell-types.md) | 富文本、链接、邮箱、公式、`@人`、日期、下拉 |
| [批量处理工具](docs/batch-utils.md) | `FeiShuUtil`、批量下载图片、随机抽样 |
| [Sheet 管理](docs/sheet-management.md) | 创建 / 复制 Sheet、属性与状态查询 |
| [消息发送](docs/message.md) | 机器人发消息：文本 / 富文本 / 卡片 |
| [API 参考与异常处理](docs/api-reference.md) | 常用方法速查、错误码与自定义刷新 |
| [文档导出](docs/EXPORT_GUIDE.md) | 异步导出任务与文件下载 |

### 开发

| 文档 | 内容 |
| --- | --- |
| [项目架构](docs/ARCHITECTURE.md) | 公共请求层、业务模块、关键实现细节 |
| [开发者贡献指南](docs/CONTRIBUTING.md) | 一键装环境、工作流、提交规范、CI/Pages 流水线 |
| [测试指南](docs/TESTING.md) | 单元测试编写、Fixtures、覆盖率明细 |
| [集成测试指南](docs/INTEGRATION_TESTS.md) | 测试表格配置、跳过与清理策略 |

## 🛠️ 开发

```bash
conda create -n feishu python=3.11 -y && conda activate feishu
./setup_dev.sh      # 安装依赖 + 配置 Git hooks
pytest -m unit      # 单元测试（无需凭证）
```

## 📄 许可证

[MIT](LICENSE) © jibuzixin
