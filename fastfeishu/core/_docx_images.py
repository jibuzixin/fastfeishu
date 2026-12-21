"""Markdown 图片的来源解析、预读取和飞书素材上传。"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO, Callable, Iterable
from urllib.parse import unquote, urljoin, urlsplit
from uuid import uuid4

import requests
import urllib3

from fastfeishu.configs.settings import get_feishu_property
from fastfeishu.core.client import FeiShuClient
from fastfeishu.exceptions.exception import FeiShuRequestException

_MAX_BYTES = 20 * 1024 * 1024
_UPLOAD_PATH = get_feishu_property().feishu.links.media.uploadAll.url

# 只改写图片目的地址，保留上下文给飞书转换。跳过围栏和行内代码示例。
_FENCE = re.compile(r"^(?:\s*>)*[ \t]*(`{3,}|~{3,})")
_INLINE = re.compile(
    r"(?P<code>`+)(?!`).*?(?P=code)(?!`)"
    r"|(?<!\\)!\[(?:\\.|[^\\\]\n])*\]\([ \t]*"
    r"(?P<src><[^>\n]+>|(?:\\.|[^()\\\s]|\([^()\n]*\))+)"
    r"""(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*\)"""
)


def _map_images(markdown: str, transform: Callable[[str], str]) -> str:
    """只改写 Markdown 图片的地址，保留标题、说明和代码示例。"""
    if "![" not in markdown:
        return markdown

    def replace(match):
        if match["code"]:
            return match[0]
        src = match["src"]
        if src.startswith("<"):
            src = src[1:-1]
        replacement = transform(re.sub(r"\\([()])", r"\1", src))
        start, end = match.span("src")
        return match.string[match.start():start] + replacement + match.string[end:match.end()]

    fence = ""
    lines = []
    for line in markdown.splitlines(keepends=True):
        match = _FENCE.match(line)
        if match and not fence:
            fence = match[1]
        elif match and match[1].startswith(fence) and not line[match.end():].strip():
            fence = ""
        elif not fence and "![" in line:
            line = _INLINE.sub(replace, line)
        lines.append(line)
    return "".join(lines)


def mask_images(markdown: str) -> tuple[str, dict[str, str]]:
    """将本地路径和带签名的 URL 暂换成普通 HTTPS 链接，不向转换服务发送原地址。"""
    sources = {}

    def mask(src: str) -> str:
        marker = f"https://fastfeishu.invalid/{uuid4().hex}.png"
        sources[marker] = src
        return marker

    return _map_images(markdown, mask), sources


def localize_images(
    markdown: str, blocks: Iterable[dict], download: Callable[[str], str],
) -> str | None:
    """用实际图片块校验官方 Markdown 的图片引用。缺图或无法匹配时由调用方决定如何处理。"""
    expected = Counter(
        (block.get("image") or {}).get("token")
        for block in blocks if block.get("block_type") == 27
    )
    if not expected:
        return markdown
    masked, sources = mask_images(markdown)
    tokens = {}
    for marker, src in sources.items():
        # 只下载本文档图片块中的 token，不访问 Markdown 里任意的 URL。
        parts = urlsplit(unquote(src)).path.split("/")
        matches = {part for part in parts if part and part in expected}
        if len(matches) != 1:
            return None
        tokens[marker] = matches.pop()
    if Counter(tokens.values()) != expected:
        return None
    return _map_images(masked, lambda marker: download(tokens[marker]))


def _public_address(host: str, port: int) -> str:
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, addr in addresses:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError("网络图片地址必须指向公网")
    return addresses[0][4][0]


def _download(url: str) -> bytes:
    """每次跳转均检查目标，直连已校验的 IP，保留原域名用于 TLS 验证。"""
    for _ in range(6):
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
            raise ValueError("网络图片仅支持不含登录凭证的 HTTP(S) 直链")
        host = parsed.hostname.encode("idna").decode("ascii")
        https = parsed.scheme == "https"
        port = parsed.port or (443 if https else 80)
        address = _public_address(host, port)
        # 图片站点不复用飞书鉴权、会话 Cookie 或本机 .netrc。
        if https:
            pool = urllib3.HTTPSConnectionPool(
                address, port, server_hostname=host, assert_hostname=host,
                cert_reqs="CERT_REQUIRED", ca_certs=requests.certs.where(),
            )
        else:
            pool = urllib3.HTTPConnectionPool(address, port)
        request = requests.Request("GET", url).prepare()
        with pool, pool.urlopen(
            "GET", request.path_url, headers={"Host": urlsplit(request.url).netloc},
            preload_content=False, redirect=False, retries=False,
            timeout=urllib3.Timeout(connect=5, read=15),
        ) as response:
            location = response.get_redirect_location()
            if location:
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f"下载图片失败，HTTP {response.status}")
            if int(response.headers.get("Content-Length", 0)) > _MAX_BYTES:
                raise ValueError("单张图片不能超过 20 MB")
            return response.read(_MAX_BYTES + 1, decode_content=False)
    raise ValueError("图片 URL 重定向次数过多")


def _read_image(source: str, base: Path) -> tuple[bytes, str]:
    url = urlsplit(source)
    if url.scheme in ("http", "https"):
        try:
            content = _download(source)
        except (OSError, urllib3.exceptions.HTTPError, requests.RequestException) as exc:
            raise ValueError(f"无法下载图片（{url.hostname}）") from exc
    else:
        if url.scheme not in ("", "file") or url.netloc:
            raise ValueError("仅支持本地图片和 HTTP(S) 网络图片")
        path = (base / unquote(url.path)).resolve()
        if not path.is_relative_to(base):
            raise ValueError("本地图片超出 image_base_dir 指定的目录")
        if not path.is_file():
            raise FileNotFoundError(f"找不到本地图片：{path}")
        with path.open("rb") as file:
            content = file.read(_MAX_BYTES + 1)
    if len(content) > _MAX_BYTES:
        raise ValueError("单张图片不能超过 20 MB")
    return content, _image_kind(content)


def _image_kind(content: bytes) -> str:
    # 检查实际文件头，防止误传 HTML 错误页或非图片文件。
    for prefix, kind in (
        (b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"),
        (b"GIF87a", "gif"), (b"GIF89a", "gif"), (b"BM", "bmp"),
    ):
        if content.startswith(prefix):
            return kind
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "webp"
    raise ValueError("无法识别图片内容，支持 PNG、JPEG、GIF、WebP 和 BMP")


def write_file(path: Path, content: bytes) -> None:
    """在同一目录完成写入后再替换目标文件，避免导出失败时截断旧文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(temp.name)
    try:
        with temp:
            temp.write(content)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


class ImageDownloader:
    """一次导出中按 token 去重，以内容摘要命名，避免同名图片互相覆盖。"""

    def __init__(self, client: FeiShuClient, directory: Path):
        self.client = client
        self.directory = directory
        self.paths = {}
        self.next_download = 0.0

    def __call__(self, token: str) -> str:
        if token in self.paths:
            return self.paths[token]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", token):
            raise FeiShuRequestException("文档中的图片 token 无效")
        if (self.directory / "images").is_symlink():
            raise ValueError("导出目录中的 images 不能是符号链接")
        delay = self.next_download - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.next_download = time.monotonic() + 0.2
        _, content = self.client.download_media_raw(token)
        kind = _image_kind(content)
        relative = f"images/{sha256(content).hexdigest()[:24]}.{kind}"
        write_file(self.directory / relative, content)
        self.paths[token] = relative
        return relative


@dataclass(frozen=True)
class _Image:
    offset: int
    size: int
    kind: str


def prepare_images(
    data: dict, sources: dict[str, str], base_dir: str | Path | None, cache: BinaryIO,
) -> dict[str, _Image]:
    """先备齐所有图片；同一来源只读取一次，上传时仍按每个块分别绑定。"""
    image_ids = {b.get("block_id") for b in data["blocks"] if b.get("block_type") == 27}
    entries = data.get("block_id_to_image_urls") or []
    urls = {item.get("block_id"): item.get("image_url") for item in entries}
    if len(entries) != len(urls) or urls.keys() != image_ids or set(urls.values()) != sources.keys():
        raise FeiShuRequestException("图片与转换结果无法对应，请检查 Markdown 图片语法，未写入文档")
    if not urls:
        return {}
    base = Path(base_dir or ".").expanduser().resolve()
    by_source = {}
    images = {}
    for temp_id, url in urls.items():
        source = sources[url]
        if source not in by_source:
            content, kind = _read_image(source, base)
            by_source[source] = _Image(cache.tell(), len(content), kind)
            cache.write(content)
        images[temp_id] = by_source[source]
    return images


def upload_images(
    client: FeiShuClient, document_id: str, result: dict, images: dict[str, _Image], cache: BinaryIO,
) -> list[dict]:
    """按嵌套块返回的 ID 映射上传素材，生成原位替换请求。"""
    ids = {row["temporary_block_id"]: row["block_id"] for row in result.get("block_id_relations") or []}
    if not all(ids.get(key) for key in images) or len({ids[key] for key in images}) != len(images):
        raise FeiShuRequestException("飞书未返回完整的图片块 ID 映射")
    updates = []
    next_upload = 0
    for temp_id, image in images.items():
        block_id = ids[temp_id]
        name = f"image.{image.kind}"
        cache.seek(image.offset)
        # 单次调用内遵守素材上传 5 QPS 限制。
        delay = next_upload - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        next_upload = time.monotonic() + 0.2
        data = client.request_data(
            "POST", _UPLOAD_PATH,
            data={
                "file_name": name, "parent_type": "docx_image", "parent_node": block_id,
                "size": str(image.size), "extra": json.dumps({"drive_route_token": document_id}),
            },
            files={"file": (name, cache.read(image.size), f"image/{image.kind}")},
            timeout=(5, 60),
        )
        if not data.get("file_token"):
            raise FeiShuRequestException("上传素材未返回 file_token")
        updates.append({"block_id": block_id, "replace_image": {"token": data["file_token"]}})
    return updates
