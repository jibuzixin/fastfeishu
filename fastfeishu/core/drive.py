"""飞书云空间文件和文件夹操作。"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Iterator
from urllib.parse import urlsplit

from fastfeishu.configs.settings import get_feishu_property
from fastfeishu.core.client import FeiShuClient, resolve_client
from fastfeishu.exceptions.exception import FeiShuException, FeiShuRequestException

if TYPE_CHECKING:
    from fastfeishu.core.folder import FeiShuFolder

_links = get_feishu_property().feishu.links.drive


def _token(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError("文件或文件夹 token 无效")
    return value


def parse_folder_token(value: str) -> str:
    """接受文件夹链接或 token。仅允许显式的空字符串表示根目录。"""
    if value == "":
        return ""
    if isinstance(value, str) and "://" in value:
        url = urlsplit(value.strip())
        match = re.fullmatch(r"/drive/folder/([a-zA-Z0-9_-]+)/?", url.path)
        if url.scheme not in ("https", "http") or not url.hostname or not match:
            raise ValueError("请传入 /drive/folder/ 链接或文件夹 token")
        return match[1]
    return _token(value)


def _check_name(name: str) -> None:
    if not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > 256:
        raise ValueError("名称不能为空且不能超过 256 个 UTF-8 字节")


class FeiShuDrive:
    """以应用身份管理云空间。空目录参数代表应用根目录。"""

    def __init__(
        self, app_id: str = None, app_secret: str = None, *,
        client: FeiShuClient | None = None, readonly: bool = False,
    ):
        self.client = resolve_client(client, app_id, app_secret)
        self._readonly = readonly

    def _deny_if_readonly(self) -> None:
        if self._readonly:
            raise FeiShuException("当前实例为只读模式，禁止写入操作")

    def folder(self, link: str) -> FeiShuFolder:
        """绑定目录，并继承当前客户端和只读模式。"""
        from fastfeishu.core.folder import FeiShuFolder

        return FeiShuFolder(link, readonly=self._readonly, client=self.client)

    def get_root_folder(self) -> dict:
        """返回根目录的 token、id 和 user_id。"""
        return self.client.request_data("GET", _links.rootMeta.url)

    def _destination(self, folder_token: str) -> str:
        return parse_folder_token(folder_token) or _token(self.get_root_folder()["token"])

    def create_folder(self, name: str, folder_token: str = "") -> dict:
        """在指定父目录创建文件夹，返回 token 和 url。"""
        self._deny_if_readonly()
        _check_name(name)
        return self.client.request_data("POST", _links.files.format("create_folder").human_repr(), json={
            "name": name, "folder_token": parse_folder_token(folder_token),
        })

    def iter_files(self, folder_token: str = "", *, page_size: int = 100) -> Iterator[dict]:
        """自动分页遍历直接子项，包含文件及文件夹。根目录不支持分页。"""
        if type(page_size) is not int or not 1 <= page_size <= 200:
            raise ValueError("page_size 应在 1 到 200 之间")
        folder = parse_folder_token(folder_token)
        params = {"folder_token": folder, "page_size": page_size} if folder else {}
        seen = set()
        while True:
            data = self.client.request_data("GET", _links.files.url, params=params)
            yield from data.get("files") or []
            if not data.get("has_more"):
                return
            token = data.get("next_page_token")
            if not token or token in seen:
                raise FeiShuRequestException("文件夹分页标记缺失或重复")
            seen.add(token)
            params = dict(params, page_token=token)

    def list_files(self, folder_token: str = "") -> list[dict]:
        """列出目录的全部直接子项。"""
        return list(self.iter_files(folder_token))

    def list_folders(self, folder_token: str = "") -> list[dict]:
        return [item for item in self.iter_files(folder_token) if item["type"] == "folder"]

    def copy_file(self, file_token: str, name: str, folder_token: str = "", *, file_type: str = "docx") -> dict:
        """返回副本的文件信息。飞书不支持复制整个文件夹。"""
        self._deny_if_readonly()
        _check_name(name)
        if file_type == "folder":
            raise ValueError("飞书不支持复制文件夹")
        path = _links.files.format(_token(file_token), "copy").human_repr()
        return self.client.request_data("POST", path, json={
            "name": name, "type": file_type, "folder_token": self._destination(folder_token),
        })["file"]

    def move_file(self, file_token: str, folder_token: str, *, file_type: str = "docx") -> dict:
        """移动文件到指定目录，传空字符串移到根目录。"""
        self._deny_if_readonly()
        path = _links.files.format(_token(file_token), "move").human_repr()
        return self.client.request_data("POST", path, json={
            "type": file_type, "folder_token": self._destination(folder_token),
        })

    def move_folder(self, folder: str, folder_token: str) -> dict:
        """移动文件夹，返回包含 task_id 的字典。"""
        return self.move_file(parse_folder_token(folder), folder_token, file_type="folder")

    def delete_folder(self, folder: str) -> dict:
        """将整个文件夹及其内容移入回收站，返回包含 task_id 的字典。"""
        self._deny_if_readonly()
        token = _token(parse_folder_token(folder))
        return self.client.request_data("DELETE", _links.files.format(token).human_repr(), params={"type": "folder"})

    def get_task_status(self, task_id: str) -> dict:
        """查询移动或删除文件夹的任务，status 为 process、success 或 fail。"""
        return self.client.request_data(
            "GET", _links.files.format("task_check").human_repr(), params={"task_id": _token(task_id)},
        )
