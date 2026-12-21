"""拦截完成编码的飞书 API 请求，不访问网络。"""

import json
from email.parser import BytesParser
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
import requests


@pytest.fixture
def http(monkeypatch):
    calls, replies = [], []

    def send(session, request, **kwargs):
        url = urlsplit(request.url)
        response = requests.Response()
        response.url = request.url
        response.status_code = 200
        if url.path.endswith("/auth/v3/tenant_access_token/internal"):
            auth.append(parse_qs(request.body))
            payload = {"code": 0, "tenant_access_token": f"token{len(auth)}"}
        else:
            if request.headers.get("Content-Type", "").startswith("multipart/form-data"):
                message = BytesParser().parsebytes(
                    f"Content-Type: {request.headers['Content-Type']}\r\n\r\n".encode() + request.body
                )
                body = {
                    part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
                    for part in message.get_payload()
                }
            else:
                body = json.loads(request.body) if request.body else None
            calls.append((
                request.method, url.path, parse_qs(url.query),
                body,
                request.headers["Authorization"],
            ))
            reply = replies.pop(0)
            if callable(reply):
                reply = reply(body)
            if isinstance(reply, bytes):
                response.raw = BytesIO(reply)
                return response
            if isinstance(reply, tuple):
                response.status_code, payload = reply
            else:
                payload = {"code": 0, "data": reply}
        response._content = json.dumps(payload).encode()
        return response

    auth = []
    monkeypatch.setattr(requests.Session, "send", send)
    return calls, replies, auth
