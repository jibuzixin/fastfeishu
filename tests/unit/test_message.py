"""
消息发送（FeiShuMessage）与自定义凭证的单元测试

所有外部 HTTP 请求都被 mock，不产生真实调用。
"""

import json
import pytest
from unittest.mock import patch, Mock

from fastfeishu.core.message import FeiShuMessage
from fastfeishu.core.request import FeiShuRequest
from fastfeishu.exceptions.exception import FeiShuRequestException


def _make_message(app_id=None, app_secret=None, token="mock_token"):
    """构造一个不发真实请求的 FeiShuMessage"""
    msg = FeiShuMessage.__new__(FeiShuMessage)
    msg._app_id = app_id
    msg._app_secret = app_secret
    msg._token_lock = __import__("threading").Lock()
    msg.tat = token
    return msg


def _mock_response(payload, status_code=200):
    resp = Mock()
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    resp.text = json.dumps(payload, ensure_ascii=False)
    resp.json.return_value = payload
    return resp


# ====================================================================== #
# 凭证：构造参数优先于环境变量
# ====================================================================== #

@pytest.mark.unit
class TestCustomCredentials:
    """构造时传入的 app_id / app_secret 优先于环境变量"""

    @patch("fastfeishu.core.request.requests.post")
    def test_request_uses_given_credentials(self, mock_post):
        mock_post.return_value = _mock_response({
            "code": 0, "msg": "success", "tenant_access_token": "tok_xxx"
        })

        req = FeiShuRequest.__new__(FeiShuRequest)
        req._app_id = "cli_given"
        req._app_secret = "secret_given"
        token = req.get_tenant_token()

        assert token == "tok_xxx"
        sent = mock_post.call_args[1]["data"]
        assert sent["app_id"] == "cli_given"
        assert sent["app_secret"] == "secret_given"

    @patch("fastfeishu.core.request.requests.post")
    def test_request_falls_back_to_env(self, mock_post, monkeypatch):
        monkeypatch.setenv("FS_APP_ID", "cli_env")
        monkeypatch.setenv("FS_APP_SECRET", "secret_env")
        mock_post.return_value = _mock_response({
            "code": 0, "msg": "success", "tenant_access_token": "tok_env"
        })

        req = FeiShuRequest.__new__(FeiShuRequest)
        req._app_id = None
        req._app_secret = None
        req.get_tenant_token()

        sent = mock_post.call_args[1]["data"]
        assert sent["app_id"] == "cli_env"
        assert sent["app_secret"] == "secret_env"

    @patch("fastfeishu.core.request.requests.post")
    def test_given_credentials_win_over_env(self, mock_post, monkeypatch):
        monkeypatch.setenv("FS_APP_ID", "cli_env")
        monkeypatch.setenv("FS_APP_SECRET", "secret_env")
        mock_post.return_value = _mock_response({
            "code": 0, "msg": "success", "tenant_access_token": "tok"
        })

        req = FeiShuRequest.__new__(FeiShuRequest)
        req._app_id = "cli_given"
        req._app_secret = "secret_given"
        req.get_tenant_token()

        sent = mock_post.call_args[1]["data"]
        assert sent["app_id"] == "cli_given"

    def test_missing_credentials_raise(self, monkeypatch):
        monkeypatch.delenv("FS_APP_ID", raising=False)
        monkeypatch.delenv("FS_APP_SECRET", raising=False)

        req = FeiShuRequest.__new__(FeiShuRequest)
        req._app_id = None
        req._app_secret = None

        with pytest.raises(ValueError):
            req.get_tenant_token()


# ====================================================================== #
# 发送消息
# ====================================================================== #

@pytest.mark.unit
class TestFeiShuMessageSend:
    """FeiShuMessage.send 的请求构造"""

    @patch("fastfeishu.core.message.requests.post")
    def test_send_text(self, mock_post):
        mock_post.return_value = _mock_response({
            "code": 0, "msg": "success",
            "data": {"message_id": "om_xxx", "chat_id": "oc_xxx"},
        })

        msg = _make_message()
        result = msg.send_text("ou_xxx", "你好")

        url = mock_post.call_args[0][0]
        body = json.loads(mock_post.call_args[1]["data"])

        assert url.endswith("/im/v1/messages?receive_id_type=open_id")
        assert body["receive_id"] == "ou_xxx"
        assert body["msg_type"] == "text"
        assert json.loads(body["content"]) == {"text": "你好"}
        assert len(body["uuid"]) <= 50
        assert result["message_id"] == "om_xxx"

    @patch("fastfeishu.core.message.requests.post")
    def test_send_text_with_chat_id(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success", "data": {}})

        msg = _make_message()
        msg.send_text("oc_xxx", "hi", receive_id_type="chat_id")

        url = mock_post.call_args[0][0]
        assert url.endswith("?receive_id_type=chat_id")

    @patch("fastfeishu.core.message.requests.post")
    def test_send_serializes_dict_content(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success", "data": {}})

        msg = _make_message()
        msg.send("ou_xxx", "text", {"text": "内容"})

        body = json.loads(mock_post.call_args[1]["data"])
        assert body["content"] == json.dumps({"text": "内容"}, ensure_ascii=False)

    @patch("fastfeishu.core.message.requests.post")
    def test_send_keeps_string_content_as_is(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success", "data": {}})

        msg = _make_message()
        msg.send("ou_xxx", "text", '{"text":"raw"}')

        body = json.loads(mock_post.call_args[1]["data"])
        assert body["content"] == '{"text":"raw"}'

    @patch("fastfeishu.core.message.requests.post")
    def test_send_post(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success", "data": {}})

        msg = _make_message()
        msg.send_post("ou_xxx", "标题", ["第一行", "第二行"])

        body = json.loads(mock_post.call_args[1]["data"])
        content = json.loads(body["content"])
        assert body["msg_type"] == "post"
        assert content["zh_cn"]["title"] == "标题"
        assert content["zh_cn"]["content"][0][0]["text"] == "第一行"

    @patch("fastfeishu.core.message.requests.post")
    def test_custom_uuid(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success", "data": {}})

        msg = _make_message()
        msg.send_text("ou_xxx", "hi", uuid="fixed-uuid-1")

        body = json.loads(mock_post.call_args[1]["data"])
        assert body["uuid"] == "fixed-uuid-1"

    @patch("fastfeishu.core.message.requests.post")
    def test_authorization_header(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success", "data": {}})

        msg = _make_message(token="tok_abc")
        msg.send_text("ou_xxx", "hi")

        headers = mock_post.call_args[1]["headers"]
        assert headers["Authorization"] == "Bearer tok_abc"

    @patch("fastfeishu.core.message.requests.post")
    def test_api_error_raises(self, mock_post):
        mock_post.return_value = _mock_response({
            "code": 230006, "msg": "Bot ability is not activated.",
        })

        msg = _make_message()
        with pytest.raises(FeiShuRequestException) as exc:
            msg.send_text("ou_xxx", "hi")

        assert exc.value.code == 230006

    def test_invalid_receive_id_type(self):
        msg = _make_message()
        with pytest.raises(ValueError):
            msg.send_text("ou_xxx", "hi", receive_id_type="not_exists")

    def test_invalid_msg_type(self):
        msg = _make_message()
        with pytest.raises(ValueError):
            msg.send("ou_xxx", "not_exists", {"text": "x"})

    def test_empty_receive_id(self):
        msg = _make_message()
        with pytest.raises(ValueError):
            msg.send_text("", "hi")

    def test_invalid_content_type(self):
        msg = _make_message()
        with pytest.raises(ValueError):
            msg.send("ou_xxx", "text", 123)


@pytest.mark.unit
class TestMessageCredentials:
    """FeiShuMessage 的凭证获取"""

    @patch("fastfeishu.core.message.requests.post")
    def test_get_token_uses_given_credentials(self, mock_post):
        mock_post.return_value = _mock_response({
            "code": 0, "msg": "success", "tenant_access_token": "tok_msg"
        })

        msg = _make_message(app_id="cli_a", app_secret="sec_b", token=None)
        assert msg.get_tenant_token() == "tok_msg"

        sent = mock_post.call_args[1]["data"]
        assert sent["app_id"] == "cli_a"
        assert sent["app_secret"] == "sec_b"

    @patch("fastfeishu.core.message.requests.post")
    def test_get_token_falls_back_to_env(self, mock_post, monkeypatch):
        monkeypatch.setenv("FS_APP_ID", "cli_env")
        monkeypatch.setenv("FS_APP_SECRET", "sec_env")
        mock_post.return_value = _mock_response({
            "code": 0, "msg": "success", "tenant_access_token": "tok_env"
        })

        msg = _make_message(token=None)
        msg.get_tenant_token()

        sent = mock_post.call_args[1]["data"]
        assert sent["app_id"] == "cli_env"

    def test_missing_credentials_raise(self, monkeypatch):
        monkeypatch.delenv("FS_APP_ID", raising=False)
        monkeypatch.delenv("FS_APP_SECRET", raising=False)

        msg = _make_message(token=None)
        with pytest.raises(ValueError):
            msg.get_tenant_token()
