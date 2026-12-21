"""飞书新版文档（Docx v1）。文档根块的 block_id 与 document_id 相同。"""

from __future__ import annotations

import re
import time
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Iterator, Literal, Optional
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from fastfeishu.configs.settings import get_feishu_property
from fastfeishu.core import _docx_images
from fastfeishu.core._docx_markdown import MarkdownRenderer, text_content
from fastfeishu.core._docx_template import template_updates
from fastfeishu.core.client import FeiShuClient, resolve_client
from fastfeishu.core.drive import FeiShuDrive, parse_folder_token
from fastfeishu.core.sheet import FeiShuSheet
from fastfeishu.exceptions.exception import FeiShuException, FeiShuRequestException

_links = get_feishu_property().feishu.links.docx
MarkdownSource = Literal["auto", "official", "blocks"]


def _token(value: str) -> str:
    """仅允许单个 ID，避免将路径或查询参数拼入请求。"""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError("文档或块 ID 无效")
    return value


def _parse_link(link: str) -> tuple[str, str]:
    if not isinstance(link, str) or not link.strip():
        raise ValueError("文档链接或 document_id 不能为空")
    link = link.strip()
    if "://" not in link:
        return "docx", _token(link)
    url = urlsplit(link)
    match = re.fullmatch(r"/(docx|wiki)/([a-zA-Z0-9_-]+)/?", url.path)
    if url.scheme not in ("https", "http") or not url.hostname or not match:
        raise ValueError("请传入新版文档 /docx/ 链接、/wiki/ 链接或 document_id")
    return match.groups()


def _elements(text: str) -> list[dict]:
    if not isinstance(text, str):
        raise TypeError("text 必须是字符串")
    return [{"text_run": {"content": text}}]


def _validate_title(title: str) -> None:
    if not isinstance(title, str) or not title.strip() or len(title) > 800:
        raise ValueError("标题不能为空，长度应为 1 到 800 个字符")


class FeiShuDocx:
    """操作一篇新版文档。凭证默认读取 FS_APP_ID / FS_APP_SECRET。

    支持直接传入 document_id、文档链接或知识库链接。可用 client 复用同一
    应用的鉴权状态。readonly=True 时禁止通过此实例修改文档。
    """

    def __init__(
        self, link: str, readonly: bool = False, app_id: str = None,
        app_secret: str = None, *, client: Optional[FeiShuClient] = None,
    ):
        kind, token = _parse_link(link)
        self._client = resolve_client(client, app_id, app_secret)
        self._readonly = readonly
        if kind == "wiki":
            data = self._client.request_data("GET", _links.wikiNode.url, params={"token": token})
            node = data["node"]
            if node["obj_type"] != "docx":
                raise ValueError("此知识库节点不是新版文档（docx）")
            token = _token(node["obj_token"])
        self._document_id = token
        self.url = f"https://feishu.cn/docx/{token}"

    @property
    def document_id(self) -> str:
        return self._document_id

    def is_readonly(self) -> bool:
        return self._readonly

    @property
    def drive(self) -> FeiShuDrive:
        """复用本实例的鉴权和只读设置。"""
        return FeiShuDrive(client=self._client, readonly=self._readonly)

    def copy(self, title: str, folder_token: str = "", *, wait: bool = True) -> FeiShuDocx:
        """复制到指定文件夹，默认在应用根目录。仅在飞书明确提示复制中时重试读取。"""
        self._deny_if_readonly()
        file = self.drive.copy_file(self.document_id, title, folder_token)
        doc = type(self)(_token(file["token"]), client=self._client)
        doc.url = file.get("url") or doc.url
        if wait:
            for attempt in range(11):
                try:
                    doc.get_metadata()
                    break
                except (FeiShuRequestException, requests.RequestException) as exc:
                    code = getattr(exc, "code", None)
                    if code != 1770020 or attempt == 10:
                        raise FeiShuRequestException(
                            f"副本已创建，读取失败。请直接检查 {doc.url}，避免重复复制。{exc}",
                            code=code,
                        ) from exc
                    time.sleep(1)
        return doc

    def move_to(self, folder_token: str) -> dict:
        """移动当前文档，保留 document_id。"""
        self._deny_if_readonly()
        return self.drive.move_file(self.document_id, folder_token)

    def replace_placeholder(self, values: dict | None = None, **kwargs) -> dict:
        """在页面标题和正文替换 {key} 或 {{key}}。支持传入字典或关键字参数。

        只修改命中的富文本块，跳过代码块和内嵌 Sheet。每批最多 200 块，
        使用上批返回的文档版本继续写入，后续批次失败时已完成的批次不会回滚。
        """
        self._deny_if_readonly()
        if values is not None and not isinstance(values, dict):
            raise TypeError("values 必须是占位符字典")
        mapping = {**(values or {}), **kwargs}
        revision = self.get_metadata()["revision_id"]
        blocks = self.iter_blocks(revision_id=revision) if mapping else ()
        updates, count = template_updates(blocks, mapping)
        for start in range(0, len(updates), 200):
            if start:
                time.sleep(0.35)
            result = self.batch_update_blocks(updates[start:start + 200], revision_id=revision)
            revision = result["document_revision_id"]
        return {"replacements": count, "updated_blocks": len(updates), "document_revision_id": revision}

    @staticmethod
    def _sheet_info(block: dict) -> dict:
        if block.get("block_type") != 30:
            raise ValueError("仅支持内嵌电子表格（Sheet），普通文档表格不能按 Sheet 操作")
        token = (block.get("sheet") or {}).get("token") or ""
        match = re.fullmatch(r"([a-zA-Z0-9]+)_([a-zA-Z0-9_-]+)", token)
        if not match:
            raise FeiShuRequestException(f"无法解析内嵌电子表格的 sheet.token，块 ID 为 {block['block_id']}")
        return {"block_id": block["block_id"], "spreadsheet_token": match[1], "sheet_id": match[2]}

    def _sheet_sections(self) -> Iterator[tuple[dict, tuple[str, ...], int]]:
        """按先序遍历标题和工作表。嵌套容器继承上级标题，内部标题不影响外部。"""
        scopes = {}
        for number, block in enumerate(self.iter_children(with_descendants=True), 1):
            parent = block.get("parent_id") or self.document_id
            stack = scopes.get(parent, ())
            level = next((i for i in range(1, 10) if block.get(f"heading{i}")), None)
            if level is not None:
                title = text_content(block[f"heading{level}"], plain=True).strip()
                stack = tuple(item for item in stack if item[0] < level) + ((level, title, number),)
                scopes[parent] = stack
            if block.get("block_id") and block["block_id"] != self.document_id:
                scopes[block["block_id"]] = stack
            if level is not None or block.get("block_type") == 30:
                yield block, tuple(item[1] for item in stack), stack[-1][2] if stack else 0

    def list_embedded_sheets(self, *, include_headings: bool = False) -> list[dict]:
        """按文档顺序列出电子表格，可额外返回标题路径、全文索引及章节内索引。"""
        results = []
        counts = {}
        for block, path, section in self._sheet_sections():
            if block.get("block_type") != 30:
                continue
            info = self._sheet_info(block)
            if include_headings:
                position = counts.get(section, 0)
                info.update(heading_path=list(path), index=len(results), section_index=position)
                counts[section] = position + 1
            results.append(info)
        return results

    def _open_sheet(self, info: dict) -> FeiShuSheet:
        link = f"https://feishu.cn/sheets/{info['spreadsheet_token']}?sheet={info['sheet_id']}"
        return FeiShuSheet(link, readonly=self._readonly, client=self._client)

    def get_embedded_sheet(
        self, index: int = 0, *, block_id: str | None = None,
        heading: str | list[str] | tuple[str, ...] | None = None,
    ) -> FeiShuSheet:
        """按全文索引、块 ID 或所属标题定位。指定标题后 index 在该标题内从 0 开始。"""
        if type(index) is not int or index < 0:
            raise ValueError("index 必须是非负整数")
        if block_id is not None:
            if index != 0 or heading is not None:
                raise ValueError("指定 block_id 时不能同时指定标题或其他索引")
            return self._open_sheet(self._sheet_info(self.get_block(block_id)))
        if heading is None:
            sheets = (b for b in self.iter_children(with_descendants=True) if b.get("block_type") == 30)
            for position, block in enumerate(sheets):
                if position == index:
                    return self._open_sheet(self._sheet_info(block))
            raise IndexError("文档中找不到指定的内嵌电子表格")

        parts = [heading] if isinstance(heading, str) else heading
        if not isinstance(parts, (tuple, list)) or not parts or any(
            not isinstance(part, str) or not part.strip() for part in parts
        ):
            raise ValueError("heading 必须是非空标题或完整标题路径")
        target = tuple(part.strip() for part in parts)
        matched = None
        selected = None
        count = 0
        # 遍历到末尾确认标题唯一，避免重名时打开错误的工作表。
        for block, path, section in self._sheet_sections():
            if block.get("block_type") != 30:
                candidate = path[-1:] if isinstance(heading, str) else path
                if candidate == target:
                    if matched is not None:
                        raise ValueError("标题重复，请指定完整标题路径或使用全文索引")
                    matched = section
            elif section == matched:
                if count == index:
                    selected = block
                count += 1
        if matched is None:
            raise ValueError(f"未找到标题：{heading}")
        if selected is None:
            raise IndexError(f"标题 {heading} 下有 {count} 张电子表格，无法获取索引 {index}")
        return self._open_sheet(self._sheet_info(selected))

    def _sheet_position(
        self, parent: str, after_heading: str | None, placeholder: str | None,
    ) -> tuple[int, int, str | None]:
        """在同一版本下查找唯一的直接子块，返回版本、插入位置和待移除的块 ID。"""
        target = after_heading if after_heading is not None else placeholder
        if not isinstance(target, str) or not target.strip():
            raise ValueError("定位文本不能为空")
        target = target.strip()
        if placeholder is not None and not re.fullmatch(r"\{\{[^{}]+\}\}|\{[^{}]+\}", target):
            raise ValueError("placeholder 请传入完整的 {key} 或 {{key}}")
        revision = self.get_metadata()["revision_id"]
        found = None
        for pos, child in enumerate(self.iter_children(parent, revision_id=revision)):
            if placeholder is not None:
                field = child.get("text")
            else:
                field = next((child[f"heading{level}"] for level in range(1, 10)
                              if child.get(f"heading{level}")), None)
            if not field or text_content(field, plain=True).strip() != target:
                continue
            if found is not None:
                raise ValueError(f"存在多个匹配的定位块，请缩小范围或改用 index：{target}")
            if placeholder is not None:
                if child.get("children") or any("text_run" not in e for e in field["elements"]):
                    raise ValueError("占位符必须独占一个无子块的纯文本段落")
                found = (revision, pos, _token(child["block_id"]))
            else:
                found = (revision, pos + 1, None)
        if found is None:
            raise ValueError(f"未找到匹配的标题或独立占位符段落：{target}")
        return found

    def create_embedded_sheet(
        self, rows: int = 3, columns: int = 3, *, parent_id: str | None = None, index: int = -1,
        after_heading: str | None = None, placeholder: str | None = None,
    ) -> FeiShuSheet:
        """默认追加，也可按索引、标题或独立占位符定位。只搜索指定父块的直接子块。"""
        self._deny_if_readonly()
        if any(type(n) is not int or not 1 <= n <= 9 for n in (rows, columns)):
            raise ValueError("初始行、列数应为 1 到 9")
        if sum((index != -1, after_heading is not None, placeholder is not None)) > 1:
            raise ValueError("index、after_heading、placeholder 只能选择一种定位方式")
        parent = self._parent(parent_id)
        revision, remove_id = -1, None
        if after_heading is not None or placeholder is not None:
            revision, index, remove_id = self._sheet_position(parent, after_heading, placeholder)
        block = {"block_type": 30, "sheet": {"row_size": rows, "column_size": columns}}
        result = self.create_blocks([block], parent_id=parent, index=index, revision_id=revision)
        try:
            created = result["children"][0]
            if not (created.get("sheet") or {}).get("token"):
                created = self.get_block(created["block_id"])
            sheet = self._open_sheet(self._sheet_info(created))
            if remove_id is not None:
                # 先插入再删除。并发编辑时禁止靠旧索引删除其他段落。
                current = result["document_revision_id"]
                if current <= revision or self.get_metadata()["revision_id"] != current:
                    raise FeiShuException("文档版本已变化")
                ids = self._child_ids(parent, current)
                if ids[index:index + 2] != [created["block_id"], remove_id]:
                    raise FeiShuException("占位符位置已变化")
                self.delete_blocks(index + 1, index + 2, parent_id=parent, revision_id=current)
            return sheet
        except (FeiShuException, requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
            raise FeiShuRequestException(
                f"表格已插入，后续操作未确认，请检查文档后再操作。原因：{exc}",
                code=getattr(exc, "code", None),
            ) from exc

    @classmethod
    def create(
        cls, title: str, folder_token: Optional[str] = None, *,
        app_id: str = None, app_secret: str = None, client: Optional[FeiShuClient] = None,
    ) -> FeiShuDocx:
        """创建文档并返回实例。默认在应用根目录，folder_token 可指定本应用创建的文件夹。"""
        _validate_title(title)
        body = {"title": title}
        if folder_token is not None:
            body["folder_token"] = parse_folder_token(folder_token)
        client = resolve_client(client, app_id, app_secret)
        data = client.request_data("POST", _links.documents.url, json=body)
        return cls(_token(data["document"]["document_id"]), client=client)

    def _path(self, *parts: str) -> str:
        return _links.documents.format(self.document_id, *parts).human_repr()

    def _parent(self, parent_id: Optional[str]) -> str:
        return self.document_id if parent_id is None else _token(parent_id)

    def get_metadata(self) -> dict:
        """获取标题、最新 revision_id 等文档信息。"""
        return self._client.request_data("GET", self._path())["document"]

    def read_text(self, lang: int = 0) -> str:
        """获取全文纯文本。lang=1 时 @用户 使用英文名。"""
        data = self._client.request_data("GET", self._path("raw_content"), params={"lang": lang})
        return data["content"]

    def read_markdown(
        self, *, include_title: bool = True, revision_id: int = -1,
        image_base_dir: str | Path | None = None, source: MarkdownSource = "auto",
    ) -> str:
        """优先读取飞书官方 Markdown。指定 image_base_dir 时将图片下载到 images/。

        source="official" 只接受官方整篇转换结果。source="blocks" 用文档块在本地
        转换，支持历史版本、去掉页面标题和补全缺失的图片引用。
        """
        if source not in ("auto", "official", "blocks"):
            raise ValueError("source 必须为 'auto'、'official' 或 'blocks'")
        whole_document = include_title and revision_id == -1
        if source == "official" and not whole_document:
            raise ValueError("官方 Markdown 接口只支持当前版本的完整文档")

        content = None
        if whole_document and source != "blocks":
            try:
                data = self._client.request_data("GET", _links.content.url, params={
                    "doc_token": self.document_id, "doc_type": "docx", "content_type": "markdown",
                })
            except FeiShuRequestException as exc:
                # 仅兼容缺少新增的接口 scope、内容超过 10 MB。文档无权访问等错误照常抛出。
                if source != "auto" or exc.code not in (99991672, 2889925):
                    raise
            else:
                content = data.get("content")
                if not isinstance(content, str):
                    raise FeiShuRequestException("获取云文档内容接口未返回 Markdown 字符串")
                if image_base_dir is None:
                    return content

        download = None
        if image_base_dir is not None:
            download = _docx_images.ImageDownloader(self._client, Path(image_base_dir).expanduser())
        renderer = MarkdownRenderer(self.iter_blocks(revision_id=revision_id), download)
        if content is not None:
            localized = _docx_images.localize_images(content, renderer.blocks.values(), download)
            if localized is not None:
                return localized
            if source == "official":
                raise FeiShuRequestException("官方 Markdown 的图片引用不完整，无法匹配全部图片块")
        return renderer.render(self.document_id, include_title)

    def export_markdown(
        self, output_path: str | Path, *, download_images: bool = True,
        include_title: bool = True, revision_id: int = -1, source: MarkdownSource = "auto",
    ) -> Path:
        """导出 UTF-8 Markdown 文件，默认将图片下载到同级 images 目录。"""
        path = Path(output_path).expanduser()
        if path.is_dir():
            raise IsADirectoryError(path)
        content = self.read_markdown(
            include_title=include_title, revision_id=revision_id, source=source,
            image_base_dir=path.parent if download_images else None,
        )
        _docx_images.write_file(path, content.encode("utf-8"))
        return path

    def set_title(
        self, title: str, *, revision_id: int = -1, client_token: Optional[str] = None,
    ) -> dict:
        """更新 Page 根块的标题，不改动正文。"""
        _validate_title(title)
        return self.update_text(self.document_id, title, revision_id=revision_id, client_token=client_token)

    def get_block(self, block_id: str, *, revision_id: int = -1) -> dict:
        """读取单个块，包括富文本和子块 ID。"""
        return self._client.request_data(
            "GET", self._path("blocks", _token(block_id)),
            params={"document_revision_id": revision_id},
        )["block"]

    def _iter_pages(self, path: str, page_size: int, revision_id: int, **params) -> Iterator[dict]:
        if not 1 <= page_size <= 500:
            raise ValueError("page_size 应在 1 到 500 之间")
        params.update(page_size=page_size, document_revision_id=revision_id)
        seen = set()
        while True:
            data = self._client.request_data("GET", path, params=params)
            yield from data.get("items") or []
            if not data.get("has_more"):
                return
            token = data.get("page_token")
            if not token or token in seen:
                raise FeiShuRequestException("飞书返回的分页标记缺失或重复，无法继续读取")
            seen.add(token)
            params = dict(params, page_token=token)

    def iter_blocks(self, *, page_size: int = 500, revision_id: int = -1) -> Iterator[dict]:
        """自动翻页，遍历文档中的全部块（包含根块）。"""
        return self._iter_pages(self._path("blocks"), page_size, revision_id)

    def iter_children(
        self, parent_id: Optional[str] = None, *, with_descendants: bool = False,
        page_size: int = 500, revision_id: int = -1,
    ) -> Iterator[dict]:
        """默认遍历直接子块。with_descendants=True 时包含父块及全部后代。"""
        path = self._path("blocks", self._parent(parent_id), "children")
        return self._iter_pages(
            path, page_size, revision_id, with_descendants=str(with_descendants).lower(),
        )

    def _deny_if_readonly(self) -> None:
        if self._readonly:
            raise FeiShuException("当前实例为只读模式，禁止写入操作")

    def _write(self, method: str, path: str, body: dict, revision_id: int, client_token: Optional[str]) -> dict:
        self._deny_if_readonly()
        params = {"document_revision_id": revision_id, "client_token": client_token or str(uuid4())}
        return self._client.request_data(method, path, params=params, json=body)

    @staticmethod
    def text_block(text: str, *, heading: int = 0) -> dict:
        """构造普通段落或 1～9 级标题，可组合后交给 create_blocks。"""
        if type(heading) is not int or not 0 <= heading <= 9:
            raise ValueError("heading 应为 0（正文）或 1 到 9（标题）")
        field = f"heading{heading}" if heading else "text"
        return {"block_type": 2 + heading, field: {"elements": _elements(text)}}

    def create_blocks(
        self, children: list[dict], *, parent_id: Optional[str] = None,
        index: int = -1, revision_id: int = -1, client_token: Optional[str] = None,
    ) -> dict:
        """一次插入 1～50 个同级块。index 从 0 开始，-1 表示追加。"""
        if not 1 <= len(children) <= 50 or index < -1:
            raise ValueError("单次创建 1 到 50 个块，index 不能小于 -1")
        path = self._path("blocks", self._parent(parent_id), "children")
        return self._write("POST", path, {"children": children, "index": index}, revision_id, client_token)

    def append_text(
        self, text: str, *, parent_id: Optional[str] = None, heading: int = 0,
        revision_id: int = -1, client_token: Optional[str] = None,
    ) -> dict:
        """在末尾追加一个段落或标题，返回新建的块。"""
        data = self.create_blocks(
            [self.text_block(text, heading=heading)], parent_id=parent_id,
            revision_id=revision_id, client_token=client_token,
        )
        return data["children"][0]

    def write_markdown(
        self, markdown: str, *, mode: Literal["overwrite", "append"] = "overwrite",
        parent_id: Optional[str] = None, index: int = -1,
        revision_id: int = -1, client_token: Optional[str] = None,
        image_base_dir: str | Path | None = None, upload_images: bool = True,
        title: str | None = None, title_from_heading: bool = False,
    ) -> dict:
        """默认原地覆盖正文，mode="append" 保留原文并追加，可指定 index 插入。

        指定 parent_id 时只处理该父块的子块。覆盖时先写入新内容，再核对版本
        和块 ID 并删除旧内容。飞书分步执行，失败时可能同时保留新旧内容。

        需开通 docx:document.block:convert 及文档编辑权限。一次最多写入
        1000 个块（含子块）。默认上传本地及公网图片，需素材上传权限。
        本地路径限定在 image_base_dir 下，默认当前工作目录。仅对可信 Markdown
        启用自动上传。默认保留原文档标题。title 显式改名，title_from_heading=True
        将开头的一级标题用作文档标题并从正文移除，二者互斥。
        """
        self._deny_if_readonly()
        parent = self._parent(parent_id)
        if mode not in ("overwrite", "append"):
            raise ValueError("mode 必须为 'overwrite' 或 'append'")
        if title is not None and title_from_heading:
            raise ValueError("title 和 title_from_heading 不能同时指定")
        if title is not None:
            _validate_title(title)
        if type(index) is not int or index < -1:
            raise ValueError("index 应为 -1 或非负整数")
        if mode == "overwrite" and index != -1:
            raise ValueError("覆盖模式不能指定插入位置，请使用 mode='append' 配合 index")
        if not isinstance(markdown, str):
            raise TypeError("markdown 必须是字符串")
        if not markdown.strip() or len(markdown) > 10_485_760:
            raise ValueError("Markdown 不能为空或超过 10485760 个字符")

        markdown, sources = _docx_images.mask_images(markdown) if upload_images else (markdown, {})
        path = _links.documents.format("blocks", "convert").human_repr()
        data = self._client.request_data(
            "POST", path, json={"content_type": "markdown", "content": markdown},
        )
        # blocks 的顺序不代表排版顺序，顶层顺序和各级 children 都必须保留。
        roots = data.get("first_level_block_ids")
        blocks = data.get("blocks")
        if not roots or not blocks:
            raise FeiShuRequestException("Markdown 转换未返回可写入的文档块")

        if title_from_heading:
            first = next((b for b in blocks if b["block_id"] == roots[0]), None)
            if not first or first.get("block_type") != 3:
                raise ValueError("title_from_heading=True 要求 Markdown 以一级标题开头")
            title = text_content(first["heading1"], plain=True).strip()
            _validate_title(title)
            roots = [*(first.get("children") or []), *roots[1:]]
            blocks.remove(first)
            if not roots:
                return self.set_title(title, revision_id=revision_id, client_token=client_token)

        self._prepare_converted_blocks(blocks)
        old_ids = []
        with SpooledTemporaryFile(max_size=8 * 1024 * 1024) as cache:
            images = _docx_images.prepare_images(data, sources, image_base_dir, cache) if upload_images else {}
            if mode == "overwrite":
                current = self.get_metadata()["revision_id"]
                if revision_id != -1 and revision_id != current:
                    raise FeiShuException("指定版本与文档当前版本不一致，已取消覆盖")
                revision_id = current
                old_ids = self._child_ids(parent, current)
            started = time.monotonic()
            result = self.create_descendants(
                roots, blocks, parent_id=parent, index=index,
                revision_id=revision_id, client_token=client_token,
            )
            if mode == "overwrite" and (result.get("document_revision_id") or 0) <= revision_id:
                raise FeiShuRequestException("未确认本次新增正文，可能重复使用了 client_token，已停止覆盖")
            if images:
                self._fill_images(result, images, cache)
        if title is not None:
            try:
                updated = self.set_title(title, revision_id=result["document_revision_id"])
                result["document_revision_id"] = updated["document_revision_id"]
            except (FeiShuException, requests.RequestException, KeyError) as exc:
                notice = "旧正文尚未删除，请检查文档。" if old_ids else "请检查后单独调用 set_title()。"
                raise FeiShuRequestException(
                    f"新正文已写入，标题更新未确认，{notice}原因：{exc}",
                    code=getattr(exc, "code", None),
                ) from exc
        if old_ids:
            # 插入、填图、改标题后，删除是第四次编辑，避开单文档 3 次/秒限制。
            if images and title is not None:
                delay = started + 1.05 - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
            self._remove_previous_body(parent, old_ids, roots, result)
        return result

    def _child_ids(self, parent: str, revision_id: int) -> list[str]:
        """只取父块的直接子块 ID，子孙块不参与删除索引计算。"""
        block = self.get_block(parent, revision_id=revision_id)
        if block.get("block_id") != parent:
            raise FeiShuRequestException("无法确认目标父块，已停止覆盖")
        return block.get("children") or []

    def _remove_previous_body(
        self, parent: str, old_ids: list[str], roots: list[str], result: dict,
    ) -> None:
        """仅删除已核对的旧前缀。发生版本冲突时不使用最新版本重试删除。"""
        try:
            revision = result["document_revision_id"]
            mapping = {
                row["temporary_block_id"]: row["block_id"]
                for row in result.get("block_id_relations") or []
            }
            new_ids = [mapping[key] for key in roots] if mapping else [
                child["block_id"] for child in result["children"]
            ]
            if (
                len(set(new_ids)) != len(roots)
                or set(new_ids).intersection(old_ids)
                or self._child_ids(parent, revision) != old_ids + new_ids
                or self.get_metadata()["revision_id"] != revision
            ):
                raise FeiShuException("文档版本或子块顺序发生变化，已停止删除")
            deleted = self.delete_blocks(0, len(old_ids), parent_id=parent, revision_id=revision)
            result["document_revision_id"] = deleted["document_revision_id"]
        except (FeiShuException, requests.RequestException, KeyError, TypeError) as exc:
            raise FeiShuRequestException(
                f"新正文已写入，旧正文删除未确认，请检查文档后再操作。原因：{exc}",
                code=getattr(exc, "code", None),
            ) from exc

    def _prepare_converted_blocks(self, blocks: list[dict]) -> None:
        """清理转换接口返回的只读字段，补齐表格子块。"""
        empty_cells = []
        for block in blocks:
            block.pop("revision_id", None)
            block.pop("parent_id", None)
            if "table" in block:
                table = block["table"]
                table.get("property", {}).pop("merge_info", None)
                # 创建表格时由 children 指定单元格，cells 是读取时的派生字段。
                cells = table.pop("cells", None)
                if cells and not block.get("children"):
                    block["children"] = cells
            if "table_cell" in block and not block.get("children"):
                # 创建嵌套块要求每个单元格至少包含一个段落。
                cell_text = dict(self.text_block(""), block_id=str(uuid4()))
                block["children"] = [cell_text["block_id"]]
                empty_cells.append(cell_text)

        blocks.extend(empty_cells)
        if len(blocks) > 1000:
            raise ValueError(f"Markdown 共 {len(blocks)} 个块，超过单次上限 1000，请分段写入")

    def _fill_images(self, result: dict, images: dict, cache) -> None:
        """填充已插入的图片块，按批次推进文档版本。"""
        try:
            updates = _docx_images.upload_images(
                self._client, self.document_id, result, images, cache,
            )
            for start in range(0, len(updates), 200):
                updated = self.batch_update_blocks(
                    updates[start:start + 200], revision_id=result["document_revision_id"],
                )
                result["document_revision_id"] = updated["document_revision_id"]
        except (FeiShuException, requests.RequestException, OSError, KeyError, ValueError) as exc:
            raise FeiShuRequestException(
                f"正文已写入，但图片未全部填充，请勿直接重复追加。原因：{exc}",
                code=getattr(exc, "code", None),
            ) from exc

    def create_descendants(
        self, children_id: list[str], descendants: list[dict], *,
        parent_id: Optional[str] = None, index: int = -1, revision_id: int = -1,
        client_token: Optional[str] = None,
    ) -> dict:
        """插入嵌套块。children_id 只列第一层临时 ID，descendants 包含整棵子树。"""
        if not 1 <= len(children_id) <= 1000 or not 1 <= len(descendants) <= 1000 or index < -1:
            raise ValueError("嵌套块和第一层 ID 均需 1 到 1000 个，index 不能小于 -1")
        path = self._path("blocks", self._parent(parent_id), "descendant")
        body = {"children_id": children_id, "descendants": descendants, "index": index}
        return self._write("POST", path, body, revision_id, client_token)

    def update_block(
        self, block_id: str, changes: dict, *, revision_id: int = -1,
        client_token: Optional[str] = None,
    ) -> dict:
        """按飞书更新块请求体修改单个块，返回完整的 data。"""
        path = self._path("blocks", _token(block_id))
        return self._write("PATCH", path, changes, revision_id, client_token)

    def update_text(
        self, block_id: str, text: str, *, revision_id: int = -1,
        client_token: Optional[str] = None,
    ) -> dict:
        """用纯文本替换指定块的全部行内元素，原富文本样式不会保留。"""
        return self.update_block(
            block_id, {"update_text_elements": {"elements": _elements(text)}},
            revision_id=revision_id, client_token=client_token,
        )

    def batch_update_blocks(
        self, requests: list[dict], *, revision_id: int = -1, client_token: Optional[str] = None,
    ) -> dict:
        """批量更新不同的块，每个请求都需带有 block_id。"""
        if not 1 <= len(requests) <= 200:
            raise ValueError("单次更新 1 到 200 个块")
        ids = {_token(item.get("block_id")) for item in requests}
        if len(ids) != len(requests):
            raise ValueError("批量更新的 block_id 不能重复")
        return self._write(
            "PATCH", self._path("blocks", "batch_update"), {"requests": requests},
            revision_id, client_token,
        )

    def delete_blocks(
        self, start_index: int, end_index: int, *, parent_id: Optional[str] = None,
        revision_id: int = -1, client_token: Optional[str] = None,
    ) -> dict:
        """按父块的直接子块位置删除，索引从 0 开始，包含起点、不包含终点。"""
        if not 0 <= start_index < end_index:
            raise ValueError("删除范围须满足 0 <= start_index < end_index")
        path = self._path("blocks", self._parent(parent_id), "children", "batch_delete")
        body = {"start_index": start_index, "end_index": end_index}
        return self._write("DELETE", path, body, revision_id, client_token)
