"""飞书即时消息（IM）发送。

与表格操作无关，属于独立能力：通过机器人向用户 / 群组发送消息。

参考：https://open.feishu.cn/document/server-docs/im-v1/message/create
"""

import json
import os
import threading
import uuid as uuid_lib
from typing import Any, Dict, List, Optional

import requests

from fastfeishu.configs.settings import get_feishu_property
from fastfeishu.exceptions.exception import FeiShuRequestException

feishu_property = get_feishu_property().feishu


class FeiShuMessage:
    """飞书消息发送器。

    与 :class:`~fastfeishu.core.sheet.FeiShuSheet` 一样，凭证优先使用构造参数，
    未传时回落到环境变量 ``FS_APP_ID`` / ``FS_APP_SECRET``。

    Example:
        >>> from fastfeishu.core import FeiShuMessage
        >>> msg = FeiShuMessage()
        >>> msg.send_text('ou_xxx', '你好')
        {'message_id': 'om_xxx', ...}
    """

    #: 支持的消息类型
    MSG_TYPES = (
        "text", "post", "image", "file", "audio", "media",
        "sticker", "interactive", "share_chat", "share_user",
    )

    #: 支持的接收者 ID 类型
    RECEIVE_ID_TYPES = ("open_id", "user_id", "union_id", "email", "chat_id")

    def __init__(self, app_id: str = None, app_secret: str = None):
        """
        :param app_id: 应用 ID，不传则读取环境变量 ``FS_APP_ID``
        :param app_secret: 应用密钥，不传则读取环境变量 ``FS_APP_SECRET``
        """
        self._app_id = app_id
        self._app_secret = app_secret
        self._token_lock = threading.Lock()
        self.tat = None
        self.refresh_tenant_token()

    # ------------------------------------------------------------------ #
    # 鉴权
    # ------------------------------------------------------------------ #

    def get_tenant_token(self) -> str:
        """获取 tenant_access_token。"""
        app_id = self._app_id if isinstance(self._app_id, str) and self._app_id else os.getenv("FS_APP_ID")
        app_secret = (
            self._app_secret
            if isinstance(self._app_secret, str) and self._app_secret
            else os.getenv("FS_APP_SECRET")
        )
        if app_id is None or app_secret is None:
            raise ValueError(
                "请设置飞书必要的环境变量：FS_APP_ID 和 FS_APP_SECRET ，"
                "如果已设置请检查是否有值（也可以在构造时直接传入 app_id / app_secret 参数）"
            )
        url = "/".join([
            feishu_property.links.baseUrl,
            feishu_property.links.auth.tenantToken.format().human_repr(),
        ]).replace("//", "/").replace(":/", "://")
        try:
            r = requests.post(url, data={"app_id": app_id, "app_secret": app_secret})
            return r.json()["tenant_access_token"]
        except Exception as e:
            raise FeiShuRequestException(f"获取 tenant_access_token 失败: {e}")

    def refresh_tenant_token(self) -> None:
        """重新获取并缓存 tenant_access_token（线程安全）。"""
        with self._token_lock:
            self.tat = self.get_tenant_token()

    # ------------------------------------------------------------------ #
    # 发送
    # ------------------------------------------------------------------ #

    def send(
        self,
        receive_id: str,
        msg_type: str,
        content: Any,
        receive_id_type: str = "open_id",
        uuid: Optional[str] = None,
    ) -> Dict[str, Any]:
        """发送消息。

        :param receive_id: 接收者 ID，类型需与 ``receive_id_type`` 对应
        :param msg_type: 消息类型，见 :attr:`MSG_TYPES`
        :param content: 消息内容。传 dict / list 时库会自动序列化成 JSON 字符串；
            传 str 时视为已经序列化好的内容，原样发送
        :param receive_id_type: 接收者 ID 类型，见 :attr:`RECEIVE_ID_TYPES`
        :param uuid: 去重标识，最长 50 字符。不传则自动生成一个
        :return: 飞书返回的消息体（``message_id`` / ``chat_id`` 等）
        """
        if receive_id_type not in self.RECEIVE_ID_TYPES:
            raise ValueError(
                f"receive_id_type 不支持：[ {receive_id_type} ]，"
                f"可选值：{', '.join(self.RECEIVE_ID_TYPES)}"
            )
        if msg_type not in self.MSG_TYPES:
            raise ValueError(
                f"msg_type 不支持：[ {msg_type} ]，可选值：{', '.join(self.MSG_TYPES)}"
            )
        if not receive_id:
            raise ValueError("receive_id 不能为空")

        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False)
        elif not isinstance(content, str):
            raise ValueError(
                f"content 类型不支持：[ {type(content).__name__} ]，"
                f"请传 dict / list 或已序列化的字符串"
            )

        uuid = uuid or uuid_lib.uuid4().hex
        body = {
            "receive_id": receive_id,
            "msg_type": msg_type,
            "content": content,
            "uuid": uuid,
        }

        url = "/".join([
            feishu_property.links.baseUrl,
            feishu_property.links.im.sendMessage.format().human_repr(),
        ]).replace("//", "/").replace(":/", "://")
        url = f"{url}?receive_id_type={receive_id_type}"

        response = requests.post(
            url,
            headers={
                "content-type": "application/json; charset=utf-8",
                "Authorization": "Bearer " + str(self.tat),
            },
            data=json.dumps(body, ensure_ascii=False),
        )
        try:
            result = response.json()
        except ValueError:
            raise FeiShuRequestException(
                f"发送消息失败，响应不是合法 JSON：{response.text[:200]}"
            )
        if result.get("code") not in (None, 0):
            raise FeiShuRequestException(
                f"\n>>>\tcode: {result.get('code')}"
                f"\n>>>\tmsg: {result.get('msg')}"
                f"\n>>>\t飞书通用异常情况查看："
                f"https://open.feishu.cn/document/server-docs/api-call-guide/generic-error-code",
                code=result.get("code"),
            )
        return result.get("data", {}) or {}

    def send_text(
        self,
        receive_id: str,
        text: str,
        receive_id_type: str = "open_id",
        uuid: Optional[str] = None,
    ) -> Dict[str, Any]:
        """发送纯文本消息。

        @人在文本里直接写 ``<at user_id="ou_xxx">名字</at>`` 即可。

        :param receive_id: 接收者 ID
        :param text: 文本内容
        :param receive_id_type: 接收者 ID 类型，默认 ``open_id``
        :param uuid: 去重标识，不传则自动生成
        """
        return self.send(
            receive_id=receive_id,
            msg_type="text",
            content={"text": text},
            receive_id_type=receive_id_type,
            uuid=uuid,
        )

    def send_post(
        self,
        receive_id: str,
        title: str,
        lines: List[str],
        receive_id_type: str = "open_id",
        uuid: Optional[str] = None,
    ) -> Dict[str, Any]:
        """发送富文本消息（post）。

        :param receive_id: 接收者 ID
        :param title: 标题
        :param lines: 正文段落列表，每个元素是一行文本
        :param receive_id_type: 接收者 ID 类型，默认 ``open_id``
        :param uuid: 去重标识，不传则自动生成
        """
        content = {
            "zh_cn": {
                "title": title,
                "content": [[{"tag": "text", "text": line}] for line in lines],
            }
        }
        return self.send(
            receive_id=receive_id,
            msg_type="post",
            content=content,
            receive_id_type=receive_id_type,
            uuid=uuid,
        )
