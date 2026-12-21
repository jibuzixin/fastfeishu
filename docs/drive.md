# 云空间与文件夹

用应用身份访问飞书云空间，先[配置凭证](getting-started.md#环境变量配置)。目录参数可使用完整的 `/drive/folder/` 链接或文件夹 token。`/wiki/` 链接指向知识库节点，不能用于绑定云盘目录。

| 任务 | 建议入口 | 返回结果 |
| --- | --- | --- |
| 反复操作同一个目录 | `FeiShuFolder(link)` | 绑定该目录的对象 |
| 管理多个目录、复制或移动文件 | `FeiShuDrive()` | 云空间客户端 |
| 从现有文档打开目录 | `doc.drive.folder(link)` | 继承文档鉴权和只读设置的目录对象 |
| 在当前目录创建文档 | `folder.create_docx(title)` | 可继续编辑的 [FeiShuDocx](docx.md) |
| 复制文档模板到当前目录 | `template.copy(title, folder.folder_token)` | 带独立链接的文档副本 |

## 先查看目录内容

以下示例只读取直接子项，不递归进入子目录。子目录也会出现在文件列表中。只需要目录时用 `list_folders()`。

```python
from fastfeishu.core import FeiShuFolder

folder = FeiShuFolder("https://example.feishu.cn/drive/folder/FolderID", readonly=True)
for item in folder.iter_files(page_size=100):
    print(item["type"], item["name"], item["token"])
```

`list_files()` 返回完整列表，`iter_files()` 自动翻页，每页可设 1～200 项。应用根目录使用空字符串，根目录不分页。绑定目录时只解析链接，第一次请求才会确认能否访问。

## 绑定文件夹

反复操作同一目录时，可以用 `FeiShuFolder` 绑定链接或 token。显式传入空字符串可绑定应用根目录。也可以通过 `drive.folder(link)` 或 `doc.drive.folder(link)` 复用鉴权和只读设置。

```python
from fastfeishu.core import FeiShuFolder

folder = FeiShuFolder("https://example.feishu.cn/drive/folder/FolderID")
print(folder.folder_token, folder.list_files(), folder.list_folders())
weekly = folder.create_folder("每周报告")
doc = weekly.create_docx("本周进度")
print(doc.url)
```

`folder.create_folder()` 返回可继续操作的子目录对象，`drive.create_folder()` 保持返回飞书的字典。绑定目录不会变更应用权限。应用身份直接创建文档时，请使用应用创建的目录。跨多个目录移动文件等操作继续使用 `FeiShuDrive`。

## 跨目录管理

`doc.drive` 复用文档的鉴权和只读设置，也可以独立创建 `FeiShuDrive()`。省略父目录时使用应用根目录。想从个人云空间直接访问副本，可以把应用加入已有文件夹并赋予编辑权限，再指定该文件夹链接。

```python
from fastfeishu.core import FeiShuDrive

drive = FeiShuDrive()
parent = "https://example.feishu.cn/drive/folder/FolderID"
print(drive.list_folders(parent))
folder = drive.create_folder("本周报告", folder_token=parent)
print(folder["url"])
for item in drive.iter_files(parent):
    print(item["type"], item["name"], item["token"])
```

| 用法 | 作用 |
| --- | --- |
| `drive.get_root_folder()` | 读取应用根目录信息 |
| `drive.list_files(parent)` | [列出目录](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/drive-v1/file/list)的直接子项，含文件夹。按需分页用 `iter_files()` |
| `drive.create_folder(name, folder_token=parent)` | [创建文件夹](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/drive-v1/file/create_folder)，返回 token 和 URL |
| `report.move_to(parent)` | 将已有文档移动到目标目录，文档 ID 保持不变 |
| `drive.move_folder(source_token, parent)` | [移动文件夹](https://open.feishu.cn/document/server-docs/docs/drive-v1/file/move)，返回异步任务 |
| `drive.delete_folder(source_token)` | [将文件夹及内容移入回收站](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/drive-v1/file/delete)，返回异步任务 |
| `drive.get_task_status(task["task_id"])` | 查询移动或删除文件夹的任务，`status` 为 `process`、`success` 或 `fail` |

按需开通列举、创建、移动、删除权限，例如 `space:document:retrieve`、`space:folder:create`、`space:document:move`、`space:document:delete`。还要保证应用对涉及的文件及目录有相应操作权限。查询异步任务可使用 `drive:drive.metadata:readonly`。

## 复制与移动文件

已打开新版文档时，使用 [doc.copy()](docx.md#复制文档并替换模板) 可直接取得副本对象。已知文件 token 时，使用 `drive.copy_file()` 返回飞书的文件信息字典。复制会创建新文件，移动会改变原文件的位置。文件夹只支持移动。

```python
from fastfeishu.core import FeiShuDrive

drive = FeiShuDrive()
target = "https://example.feishu.cn/drive/folder/TargetID"
copied = drive.copy_file("DocID", "报告副本", folder_token=target)
print(copied["url"])
```

文件类型默认是 `docx`。复制独立电子表格时传入工作簿 token 和 `file_type="sheet"`。复制和创建文件夹时，名称最长为 256 个 UTF-8 字节。

## 查询异步任务

移动或删除文件夹提交后，先保存返回的 `task_id`。可用下面的代码查询进度，避免重复提交。删除会影响整个文件夹及其内容。

```python
from fastfeishu.core import FeiShuDrive

drive = FeiShuDrive(readonly=True)
result = drive.get_task_status("替换为已有任务 ID")
print(result["status"])
```

`process` 表示仍在执行，稍后用同一 ID 查询。`success` 表示完成。`fail` 表示失败，请检查任务返回值及源目录、目标目录的权限。
