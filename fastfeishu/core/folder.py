"""绑定单个云空间文件夹，复用 Drive 和 Docx 的操作。"""

from __future__ import annotations

from typing import Iterator

from fastfeishu.core.client import FeiShuClient
from fastfeishu.core.docx import FeiShuDocx
from fastfeishu.core.drive import FeiShuDrive, parse_folder_token


class FeiShuFolder:
    """传入文件夹链接或 token，空字符串显式绑定应用根目录。"""

    def __init__(
        self, link: str, readonly: bool = False, app_id: str = None,
        app_secret: str = None, *, client: FeiShuClient | None = None,
    ):
        self._token = parse_folder_token(link)
        self._drive = FeiShuDrive(app_id, app_secret, client=client, readonly=readonly)

    @property
    def folder_token(self) -> str:
        return self._token

    def iter_files(self, *, page_size: int = 100) -> Iterator[dict]:
        return self._drive.iter_files(self._token, page_size=page_size)

    def list_files(self) -> list[dict]:
        return self._drive.list_files(self._token)

    def list_folders(self) -> list[dict]:
        return self._drive.list_folders(self._token)

    def create_folder(self, name: str) -> FeiShuFolder:
        """创建子文件夹并返回绑定到该目录的实例。"""
        data = self._drive.create_folder(name, self._token)
        return self._drive.folder(data["token"])

    def create_docx(self, title: str) -> FeiShuDocx:
        """在当前文件夹创建新版文档，沿用飞书对应用创建目录的限制。"""
        self._drive._deny_if_readonly()
        return FeiShuDocx.create(title, folder_token=self._token or None, client=self._drive.client)
