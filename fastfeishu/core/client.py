"""飞书开放平台的公共鉴权、请求与错误处理。"""

from __future__ import annotations

import os
import threading

import requests

from fastfeishu.helpers import extract_filename_from_response
from fastfeishu.configs.settings import get_feishu_property
from fastfeishu.exceptions.exception import FeiShuException, FeiShuRequestException

feishu_property = get_feishu_property().feishu  # 读取配置文件

# tenant_access_token 失效相关错误码（来自飞书通用错误码文档）。
# 命中任一码时，_do_request 会自动重新获取 tenant_access_token 并重试一次。
#   99991663: tenant_access_token 过期/无效（主码，文档明确要求重新获取）
#   99991665: invalid tenant code（tenant_access_token 非法）
#   4001    : Invalid token, please refresh
#   20013   : tenant access token invalid
#   20005   : invalid access_token
TENANT_TOKEN_EXPIRED_CODES = frozenset({99991663, 99991665, 4001, 20013, 20005})


class FeiShuClient:
    """与具体资源无关的客户端，默认维护独立的租户凭证，可显式复用其他实例的鉴权。"""

    base_url = feishu_property.links.baseUrl
    link_auth = feishu_property.links.auth
    link_media = feishu_property.links.media

    _shared_client = None

    def __init__(self, app_id: str = None, app_secret: str = None, *, client=None):
        if client is not None:
            self._shared_client = resolve_client(client, app_id, app_secret)
            return
        # 多线程并发命中 token 失效时，用锁 + 代际计数器去重，只刷新一次
        self._tat_lock = threading.Lock()
        self._tat_epoch = 0
        self.tat = None
        # 未显式指定时回落到环境变量 FS_APP_ID / FS_APP_SECRET
        self._app_id = app_id
        self._app_secret = app_secret
        self.refresh_tenant_token()

    @property
    def tat(self):
        return self._shared_client.tat if self._shared_client is not None else self._tat

    @tat.setter
    def tat(self, token):
        if self._shared_client is not None:
            self._shared_client.tat = token
        else:
            self._tat = token

    def get_tenant_token(self):
        """获取 tenant_access_token。

        凭证优先使用构造时传入的 ``app_id`` / ``app_secret``，
        未传则读取环境变量 ``FS_APP_ID`` / ``FS_APP_SECRET``。
        """
        if isinstance(self._shared_client, FeiShuClient):
            return self._shared_client.get_tenant_token()
        app_id = self._app_id if isinstance(self._app_id, str) and self._app_id else os.getenv("FS_APP_ID")
        app_secret = (
            self._app_secret
            if isinstance(self._app_secret, str) and self._app_secret
            else os.getenv("FS_APP_SECRET")
        )
        if app_id is None or app_secret is None:
            raise ValueError(
                f"请设置飞书必要的环境变量：FS_APP_ID 和 FS_APP_SECRET ，如果已设置请检查是否有值"
                f"（也可以在构造时直接传入 app_id / app_secret 参数）"
            )
        url = self._build_url(self.link_auth.tenantToken.format().human_repr())
        post_data = {
            "app_id": app_id,
            "app_secret": app_secret,
        }
        try:
            r = requests.post(url, data=post_data)
            return r.json()["tenant_access_token"]
        except Exception as e:
            raise FeiShuException("Error happened when get tat token: %s" % e)

    def refresh_tenant_token(self) -> None:
        """手动重新获取 tenant_access_token 并更新 ``self.tat``。

        供用户主动刷新鉴权；也由 ``_do_request`` 在检测到 token 失效错误码时
        自动调用后重试一次。线程安全：内部加锁。
        """
        if self._shared_client is not None:
            return self._shared_client.refresh_tenant_token()
        with self._tat_lock:
            self.tat = self.get_tenant_token()
            self._tat_epoch += 1

    def _ensure_fresh_token(self, used_epoch: int) -> None:
        """并发场景下 token 失效的去重刷新。

        多个线程同时命中 token 失效码时，只让首个进锁的线程真正调用
        ``get_tenant_token``；后续线程发现 ``_tat_epoch`` 已变（说明已被刷新过），
        直接复用新 token，跳过重复刷新。``used_epoch`` 是本次失效请求所用 token
        对应的代际，在请求发出前捕获。
        """
        with self._tat_lock:
            if self._tat_epoch == used_epoch:
                # 自我请求到进锁期间无人刷新 → 由我刷新
                self.tat = self.get_tenant_token()
                self._tat_epoch += 1
            # 否则：已有其他线程刷新过，self.tat 已是最新，直接复用

    def _do_request(
        self,
        method: str,
        url: str,
        *,
        check_body: bool = True,
        retry_on_auth: bool = True,
        **kwargs,
    ) -> requests.Response:
        """统一 HTTP 入口：发起请求 + 响应校验 + token 失效自动重试一次。

        所有业务请求方法都应通过此入口发送请求，以获得统一的错误处理与
        ``tenant_access_token`` 失效自动刷新重试能力。

        Args:
            method: HTTP 方法，如 ``"GET"`` / ``"POST"`` / ``"PUT"`` / ``"DELETE"``
            url: 完整请求 URL
            check_body: 是否在 HTTP 2xx 时校验业务 ``code``。二进制流式下载
                传 ``False`` 仅做 HTTP 层校验。
            retry_on_auth: 是否在命中 token 失效码时刷新重试。重试调用时置 ``False``
                防止无限递归。
            **kwargs: 透传给 ``requests.request``（如 ``data`` / ``stream`` / ``timeout``）。
                ``headers`` 缺省时用 ``_get_request_headers()``。
        """
        if self._shared_client is not None:
            return self._shared_client._do_request(
                method, url, check_body=check_body, retry_on_auth=retry_on_auth, **kwargs
            )
        used_epoch = self._tat_epoch  # 本次请求所用 token 的代际，用于并发去重
        if "headers" not in kwargs:
            headers = self._get_request_headers()
            if "files" in kwargs:
                # multipart 的 Content-Type 及 boundary 由 requests 按实际请求体生成。
                headers.pop("content-type", None)
            kwargs["headers"] = headers
        # 按动词派发到 requests.get/post/put/delete（而非 requests.request），
        # 这样上层对具体动词的 mock 仍能生效
        doer = getattr(requests, method.lower())
        response = doer(url, **kwargs)
        try:
            self._raise_for_status(response, check_body=check_body)
        except FeiShuRequestException as e:
            if retry_on_auth and e.code in TENANT_TOKEN_EXPIRED_CODES:
                # 并发下只刷新一次：若别的线程已刷新过（代际已变），则复用新 token
                self._ensure_fresh_token(used_epoch)
                kwargs["headers"] = dict(kwargs["headers"], Authorization=f"Bearer {self.tat}")
                return self._do_request(
                    method, url, check_body=check_body, retry_on_auth=False, **kwargs
                )
            raise
        return response

    def _get_request_headers(self) -> dict:
        """返回请求头"""
        return {
            "content-type": "application/json; charset=utf-8",
            "Authorization": "Bearer " + str(self.tat),
        }

    def _build_url(self, link_cfg: str):
        u = '/'.join([self.base_url, link_cfg,]).replace('//', '/')
        return u.replace(':/', '://')

    def _raise_for_status(self, response: requests.Response, check_body: bool = True) -> None:
        """
        统一响应检查：HTTP 非 2xx 或业务 ``code != 0`` 时，抛出携带完整错误信息的
        ``FeiShuRequestException``。这是本包唯一的响应错误检查点。

        飞书 API 即便在 HTTP 4xx/5xx 时，响应体通常仍是 JSON，包含业务错误码
        ``code`` 和错误描述 ``msg``。直接使用 ``response.raise_for_status()`` 只能
        得到状态码（如 "400 Client Error"），丢失服务端的具体错误原因。

        两种错误场景：
        - **HTTP 非 2xx**：解析响应体（JSON 优先，否则回退纯文本），抛带 HTTP 状态码 +
          业务 code + msg 的异常。
        - **HTTP 200 但业务 ``code != 0``**：解析 JSON 响应体，抛带 code + msg 的异常。

        Args:
            response: ``requests.Response`` 对象
            check_body: 是否在 HTTP 2xx 时进一步校验业务 ``code``。二进制流式下载
                （图片 / 导出文件）的响应体不是 JSON，应传 ``False`` 仅做 HTTP 层校验，
                避免触碰流。
        """
        try:
            response.raise_for_status()
        except requests.HTTPError:
            code = msg = None
            try:
                body = response.json()
                if isinstance(body, dict):
                    code = body.get("code")
                    msg = body.get("msg")
            except ValueError:
                # 响应体不是 JSON（如网关 5xx 返回 HTML 错误页），回退到纯文本
                raw = (response.text or "").strip()
                if raw:
                    msg = raw[:500]
            parts = [f"HTTP {response.status_code} {response.reason}"]
            if code is not None:
                parts.append(f"code: {code}")
            if msg:
                parts.append(f"msg: {msg}")
            parts.append(f"url: {response.url}")
            parts.append("飞书通用异常情况查看：https://open.feishu.cn/document/server-docs/api-call-guide/generic-error-code")
            raise FeiShuRequestException("\n>>>\t" + "\n>>>\t".join(parts), code=code)

        # HTTP 2xx：按需校验业务 code（二进制响应跳过）
        if not check_body:
            return
        try:
            body = response.json()
        except ValueError:
            # 非 JSON 响应（如纯文本），无业务 code 可查
            return
        if isinstance(body, dict) and body.get("code") not in (None, 0):
            raise FeiShuRequestException(
                f"\n>>>\tcode: {body.get('code')}"
                f"\n>>>\tmsg: {body.get('msg')}"
                f"\n>>>\turl: {response.url}"
                f"\n>>>\t飞书通用异常情况查看：https://open.feishu.cn/document/server-docs/api-call-guide/generic-error-code",
                code=body.get("code"),
            )

    def download_media_raw(
        self,
        file_token: str,
        *,
        extra: str | None = None,
        chunk_size: int = 8192,
        timeout: int = 30,
    ) -> tuple[str | None, bytes]:
        """
        所有下载方法的底层实现.[文档](https://open.feishu.cn/document/server-docs/docs/drive-v1/media/download)

        Return:
            返回一个元组(文件名.扩展名--可能为 None, 二进制数据)
        """
        image_down_url = self.link_media.imageDownload.format(FILE_TOKEN=file_token)
        if extra:
            image_down_url = image_down_url.with_query(extra=extra)

        url = self._build_url(image_down_url.human_repr())
        # 二进制流式下载：自定义鉴权头、stream、仅 HTTP 层校验（不读 body 避免消耗流）
        # token 失效时 _do_request 会自动刷新并用新 token 重建 Authorization 头重试
        response = self._do_request(
            "GET", url,
            headers={"Authorization": f"Bearer {self.tat}"},
            stream=True,
            timeout=timeout,
            check_body=False,
        )

        filename = extract_filename_from_response(response)

        chunks = [
            chunk for chunk in response.iter_content(chunk_size=chunk_size) if chunk
        ]
        return filename, b"".join(chunks)

    def request_data(self, method: str, path: str, **kwargs) -> dict:
        """请求返回 JSON 对象的接口，解包飞书响应的 data 字段。"""
        response = self._do_request(method, self._build_url(path), **kwargs)
        try:
            body = response.json()
        except ValueError as exc:
            raise FeiShuRequestException("飞书响应不是合法 JSON") from exc
        if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
            raise FeiShuRequestException("飞书响应缺少有效的 data 对象")
        return body["data"]


def resolve_client(
    client: FeiShuClient | None, app_id: str | None, app_secret: str | None,
) -> FeiShuClient:
    if client is None:
        return FeiShuClient(app_id, app_secret)
    if app_id is not None or app_secret is not None:
        raise ValueError("指定 client 时不能同时传入应用凭证")
    return client
