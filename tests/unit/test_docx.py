"""在 requests 完成 URL 和请求体编码之后拦截请求，不访问飞书。"""

import json
import re
from io import BytesIO
from uuid import UUID

import pytest
import urllib3

from fastfeishu.configs.settings import get_feishu_property
from fastfeishu.core import FeiShuDocx, FeiShuSheet, _docx_images
from fastfeishu.exceptions.exception import FeiShuException, FeiShuRequestException
from fastfeishu.models.feishu_cfg import LinksSettings

pytestmark = pytest.mark.unit
ROOT = "/open-apis/docx/v1/documents"
DOC = ROOT + "/Doc1"


def test_open_read_and_get_block(http):
    calls, replies, auth = http
    info = {"title": "周报", "revision_id": 3, "document_id": "Doc1"}
    replies.extend([{"document": info}, {"content": "周报\n"}, {"block": {"block_id": "B"}}])
    doc = FeiShuDocx("https://example.feishu.cn/docx/Doc1/?from=share#B", readonly=True)
    assert len(auth) == 1 and not calls
    assert doc.document_id == "Doc1" and doc.is_readonly()
    assert doc.get_metadata() == info
    assert doc.read_text(lang=1) == "周报\n"
    assert doc.get_block("B", revision_id=3) == {"block_id": "B"}
    assert calls == [
        ("GET", DOC, {}, None, "Bearer token1"),
        ("GET", DOC + "/raw_content", {"lang": ["1"]}, None, "Bearer token1"),
        ("GET", DOC + "/blocks/B", {"document_revision_id": ["3"]}, None, "Bearer token1"),
    ]


@pytest.mark.parametrize("link", ["", " ", None, "https://x/sheets/Sheet1", "https://x/doc/old",
                                  "https://x/docx/", "Doc1/blocks", "../", "Doc?x=1"])
def test_invalid_link_before_auth(http, link):
    with pytest.raises(ValueError):
        FeiShuDocx(link)
    assert not http[2]


def test_wiki_resolves_obj_token(http):
    calls, replies, _ = http
    replies.extend([{"node": {"obj_type": "docx", "obj_token": "Doc1"}}, {"content": "正文"}])
    doc = FeiShuDocx("https://example.feishu.cn/wiki/Node1?from=copy")
    assert doc.read_text() == "正文"
    assert calls[0][:3] == ("GET", "/open-apis/wiki/v2/spaces/get_node", {"token": ["Node1"]})
    assert calls[1][1] == DOC + "/raw_content"
    replies.append({"node": {"obj_type": "sheet", "obj_token": "sheet1"}})
    with pytest.raises(ValueError, match="不是新版文档"):
        FeiShuDocx("https://example.feishu.cn/wiki/Node2")


def test_create_and_append_reuse_auth(http):
    calls, replies, auth = http
    replies.extend([{"document": {"document_id": "Doc1"}}, {"children": [{"block_id": "B"}]}])
    doc = FeiShuDocx.create("周报", "folder123", app_id="id", app_secret="secret")
    assert doc.append_text("进度", heading=2)["block_id"] == "B"
    assert auth == [{"app_id": ["id"], "app_secret": ["secret"]}]
    assert calls[0][:4] == ("POST", ROOT, {}, {"title": "周报", "folder_token": "folder123"})
    method, path, query, body, _ = calls[1]
    assert (method, path) == ("POST", DOC + "/blocks/Doc1/children")
    assert query["document_revision_id"] == ["-1"]
    assert UUID(query["client_token"][0]).version == 4
    assert body == {"index": -1, "children": [
        {"block_type": 4, "heading2": {"elements": [{"text_run": {"content": "进度"}}]}},
    ]}


def test_iter_blocks_lazy_pagination(http):
    calls, replies, _ = http
    replies.extend([
        {"items": [{"block_id": "Doc1"}], "has_more": True, "page_token": "next+/="},
        {"items": [{"block_id": "B"}], "has_more": False},
    ])
    blocks = FeiShuDocx("Doc1").iter_blocks(page_size=1, revision_id=7)
    assert not calls
    assert next(blocks)["block_id"] == "Doc1"
    assert len(calls) == 1
    assert list(blocks) == [{"block_id": "B"}]
    query = {"page_size": ["1"], "document_revision_id": ["7"]}
    assert calls[0][:3] == ("GET", DOC + "/blocks", query)
    assert calls[1][2] == dict(query, page_token=["next+/="])


def test_sheet_to_docx_with_one_login(http):
    calls, replies, auth = http
    replies.extend([
        {"valueRange": {"values": [["整理反馈", "已完成"]]}},
        {"document": {"document_id": "Doc1"}},
        {"document_revision_id": 2},
    ])
    sheet = FeiShuSheet("https://example.feishu.cn/sheets/SheetID?sheet=Tab1", readonly=True)
    rows = sheet.read("A2:B6")
    report = FeiShuDocx.create("本周进度", client=sheet.raw_request)
    blocks = [report.text_block("任务进展", heading=1)]
    blocks.extend(report.text_block(f"{name}：{status}") for name, status in rows)
    assert report.create_blocks(blocks)["document_revision_id"] == 2
    assert len(auth) == 1
    assert calls[0][1].endswith("/SheetID/values/Tab1!A2:B6")
    assert calls[1][3] == {"title": "本周进度"}
    assert calls[2][3]["children"][1] == report.text_block("整理反馈：已完成")
    with pytest.raises(ValueError, match="client"):
        FeiShuDocx("Doc1", client=sheet.raw_request, app_id="other")
    with pytest.raises(TypeError, match="字符串"):
        report.append_text(None)


@pytest.mark.parametrize("token", [None, "same"])
def test_bad_page_token_stops_iteration(http, token):
    calls, replies, _ = http
    replies.extend([{"items": [], "has_more": True, "page_token": token}] * 2)
    with pytest.raises(FeiShuRequestException, match="分页"):
        list(FeiShuDocx("Doc1").iter_children("A", with_descendants=True))
    assert calls[0][1] == DOC + "/blocks/A/children"
    assert calls[0][2]["with_descendants"] == ["true"]
    assert len(calls) == (2 if token else 1)


def test_create_siblings_and_descendants(http):
    calls, replies, _ = http
    doc = FeiShuDocx("Doc1")
    replies.extend([{"document_revision_id": 2}, {"block_id_relations": [{"block_id": "A"}]}])
    first = doc.text_block("一")
    assert first == {"block_type": 2, "text": {"elements": [{"text_run": {"content": "一"}}]}}
    assert doc.create_blocks([first], parent_id="P", index=0)["document_revision_id"] == 2
    assert calls[0][1] == DOC + "/blocks/P/children"
    assert calls[0][3] == {"index": 0, "children": [first]}
    tree = [dict(first, block_id="a", children=["b"]), dict(doc.text_block("二"), block_id="b")]
    result = doc.create_descendants(["a"], tree)
    assert result["block_id_relations"] == [{"block_id": "A"}]
    assert calls[1][:2] == ("POST", DOC + "/blocks/Doc1/descendant")
    assert calls[1][3] == {"children_id": ["a"], "descendants": tree, "index": -1}


def test_edit_batch_and_delete(http):
    calls, replies, _ = http
    doc = FeiShuDocx("Doc1")
    replies.extend([{"document_revision_id": i} for i in [2, 3, 4]])
    change = {"update_text_elements": {"elements": [{"text_run": {"content": "改"}}]}}
    assert doc.update_text("B", "改")["document_revision_id"] == 2
    assert calls[0][:2] == ("PATCH", DOC + "/blocks/B")
    assert calls[0][3] == change
    ops = [dict(change, block_id="B"), dict(change, block_id="C")]
    doc.batch_update_blocks(ops)
    assert calls[1][:2] == ("PATCH", DOC + "/blocks/batch_update")
    assert calls[1][3] == {"requests": ops}
    doc.delete_blocks(0, 1, parent_id="P", revision_id=3, client_token="custom")
    assert calls[2][:4] == (
        "DELETE", DOC + "/blocks/P/children/batch_delete",
        {"document_revision_id": ["3"], "client_token": ["custom"]},
        {"start_index": 0, "end_index": 1},
    )


def test_readonly_blocks_all_edits(http):
    doc = FeiShuDocx("Doc1", readonly=True)
    for write in [
        lambda: doc.append_text("内容"),
        lambda: doc.create_descendants(["a"], [{"block_id": "a"}]),
        lambda: doc.update_text("B", "修改"),
        lambda: doc.batch_update_blocks([{"block_id": "B"}]),
        lambda: doc.delete_blocks(0, 1),
    ]:
        with pytest.raises(FeiShuException, match="只读"):
            write()
    assert not http[0]


def test_validate_before_any_write(http):
    doc = FeiShuDocx("Doc1")
    for invalid in [
        lambda: FeiShuDocx.create(""),
        lambda: list(doc.iter_blocks(page_size=501)),
        lambda: doc.append_text("内容", heading=10),
        lambda: doc.create_blocks([{}] * 51),
        lambda: doc.create_blocks([{}], parent_id=""),
        lambda: doc.create_descendants([], []),
        lambda: doc.update_text("../", "内容"),
        lambda: doc.batch_update_blocks([{"block_id": "B"}] * 2),
        lambda: doc.batch_update_blocks([{}] * 201),
        lambda: doc.delete_blocks(-1, 1),
        lambda: doc.delete_blocks(2, 2),
    ]:
        with pytest.raises(ValueError):
            invalid()
    assert not http[0]


def test_expired_token_reuses_write_idempotency_key(http):
    calls, replies, auth = http
    replies.extend([(401, {"code": 99991663, "msg": "expired"}), {"children": [{"block_id": "B"}]}])
    assert FeiShuDocx("Doc1").append_text("只追加一次") == {"block_id": "B"}
    assert len(auth) == 2
    assert calls[0][:4] == calls[1][:4]
    assert [call[4] for call in calls] == ["Bearer token1", "Bearer token2"]


def test_api_error_and_missing_data(http):
    calls, replies, _ = http
    replies.extend([(200, {"code": 1770006, "msg": "invalid"}), (200, {"code": 0})])
    doc = FeiShuDocx("Doc1")
    with pytest.raises(FeiShuRequestException) as error:
        doc.get_metadata()
    assert error.value.code == 1770006
    with pytest.raises(FeiShuRequestException, match="data"):
        doc.get_metadata()
    assert len(calls) == 2


def test_write_markdown_preserves_structure_and_order(http):
    calls, replies, _ = http
    markdown = """# 回归报告

- 接口
    1. 查询

| 模块 | 结果 |
| --- | --- |
| 查询 | 通过 |

~~~python
print("完成")
~~~
"""
    # 转换接口返回的 blocks 可以乱序，且包含创建接口不接受的只读属性。
    cells = ["c1", "c2", "c3", "c4"]
    props = {"row_size": 2, "column_size": 2, "column_width": [100, 120]}
    roots = ["title", "bullet", "table", "code"]
    code = {"style": {"language": 49}, "elements": [{"text_run": {"content": 'print("完成")'}}]}
    blocks = [
        {"block_id": "code", "block_type": 14, "code": code},
        {"block_id": "table", "block_type": 31, "children": cells,
         "table": {"cells": cells, "property": dict(props, merge_info=[{"row_span": 1}])}},
        {"block_id": "sub", "block_type": 13, "ordered": {}, "parent_id": "bullet"},
        {"block_id": "bullet", "block_type": 12, "bullet": {}, "children": ["sub"]},
        dict(FeiShuDocx.text_block("回归报告", heading=1), block_id="title", revision_id=0),
    ]
    for cell, value in zip(cells, ["模块", "结果", "查询", "通过"]):
        blocks.append({"block_id": cell, "block_type": 32, "table_cell": {}, "children": [cell + "t"]})
        blocks.append(dict(FeiShuDocx.text_block(value), block_id=cell + "t"))
    replies.extend([{"first_level_block_ids": roots, "blocks": blocks}, {"document_revision_id": 8}])
    doc = FeiShuDocx("Doc1")
    result = doc.write_markdown(markdown, parent_id="P", index=0, revision_id=7, client_token="fixed", mode="append")
    assert result == {"document_revision_id": 8}
    assert calls[0][:4] == (
        "POST", ROOT + "/blocks/convert", {}, {"content_type": "markdown", "content": markdown},
    )
    method, path, params, body, _ = calls[1]
    assert (method, path) == ("POST", DOC + "/blocks/P/descendant")
    assert params == {"document_revision_id": ["7"], "client_token": ["fixed"]}
    assert body["children_id"] == roots and body["index"] == 0
    sent = {b["block_id"]: b for b in body["descendants"]}
    assert "revision_id" not in sent["title"] and "heading1" in sent["title"]
    assert sent["bullet"]["children"] == ["sub"] and "ordered" in sent["sub"]
    assert sent["table"]["table"] == {"property": props}
    assert sent["table"]["children"] == cells
    assert sent["c4"]["children"] == ["c4t"]
    assert sent["c4t"]["text"]["elements"][0]["text_run"]["content"] == "通过"
    assert sent["code"]["code"] == code


def test_markdown_append_and_empty_cell(http):
    calls, replies, _ = http
    replies.extend([{"first_level_block_ids": ["t"], "blocks": [
        {"block_id": "t", "block_type": 31, "table": {"cells": ["c"]}},
        {"block_id": "c", "block_type": 32, "table_cell": {}},
    ]}, {"document_revision_id": 2}])
    FeiShuDocx("Doc1").write_markdown("| |\n| --- |", mode="append")
    assert calls[1][1] == DOC + "/blocks/Doc1/descendant"
    body = calls[1][3]
    assert body["index"] == -1
    table, cell, text = body["descendants"]
    assert table["children"] == ["c"] and cell["children"] == [text["block_id"]]
    assert text["text"] == FeiShuDocx.text_block("")["text"]


def test_markdown_validates_before_conversion(http):
    doc = FeiShuDocx("Doc1")
    with pytest.raises(FeiShuException, match="只读"):
        FeiShuDocx("Doc1", readonly=True).write_markdown("# 私有内容")
    with pytest.raises(TypeError):
        doc.write_markdown(None)
    with pytest.raises(ValueError):
        doc.write_markdown("  \n")
    with pytest.raises(ValueError):
        doc.write_markdown("文本", index=-2)
    assert not http[0]


def test_markdown_no_edit_on_failed_or_oversized_conversion(http):
    calls, replies, _ = http
    doc = FeiShuDocx("Doc1")
    replies.extend([
        (403, {"code": 99991672, "msg": "permission denied"}),
        {"first_level_block_ids": [], "blocks": []},
        {"first_level_block_ids": ["t"], "blocks": [{"block_id": str(i)} for i in range(1001)]},
    ])
    with pytest.raises(FeiShuRequestException) as exc:
        doc.write_markdown("无转换权限")
    assert exc.value.code == 99991672
    with pytest.raises(FeiShuRequestException, match="转换"):
        doc.write_markdown("空结果")
    with pytest.raises(ValueError, match="1000"):
        doc.write_markdown("大表格")
    assert all(call[1] == ROOT + "/blocks/convert" for call in calls)


def test_legacy_config_defaults():
    legacy = get_feishu_property().feishu.links.model_dump(exclude={"docx"})
    links = LinksSettings(**legacy)
    assert links.docx.documents.url == "docx/v1/documents"
    assert links.docx.content.url == "docs/v1/content"
    assert links.docx.wikiNode.url == "wiki/v2/spaces/get_node"
    assert links.media.uploadAll.url == "drive/v1/medias/upload_all"


_PNG = b"\x89PNG\r\n\x1a\nexample"
_JPEG = b"\xff\xd8\xffexample"
_UPLOAD = "/open-apis/drive/v1/medias/upload_all"


def _image_conversion(body):
    urls = re.findall(r"https://fastfeishu\.invalid/\w+\.png", body["content"])
    images = [{"block_id": f"tmp{i}", "image_url": url} for i, url in enumerate(urls)]
    return {
        "first_level_block_ids": [entry["block_id"] for entry in images],
        "blocks": [
            {"block_id": entry["block_id"], "block_type": 27, "image": {"token": ""}}
            for entry in reversed(images)
        ],
        "block_id_to_image_urls": images,
    }


def _created_images(count=1):
    return {
        "document_revision_id": 8,
        "block_id_relations": [
            {"temporary_block_id": f"tmp{i}", "block_id": f"real{i}"}
            for i in reversed(range(count))
        ],
    }


def test_markdown_local_and_remote_images_keep_nested_positions(http, tmp_path, monkeypatch):
    calls, replies, _ = http
    (tmp_path / "测试 图片.png").write_bytes(_PNG)
    url = "https://img.example.com/api/(abc)?signature=private"
    markdown = f"""![本地](<测试 图片.png> "说明")

- 示例

  ![网络]({url})

| 示例 |
| --- |
| ![重复]({url}) |

`![代码](ignore.png)`

```markdown
![代码](ignore2.png)
```
"""
    downloads = []
    monkeypatch.setattr(_docx_images.time, "sleep", lambda _: None)
    monkeypatch.setattr(_docx_images, "_download", lambda src: downloads.append(src) or _JPEG)

    def convert(body):
        text = body["content"]
        assert "private" not in text and "测试 图片" not in text
        assert "![代码](ignore.png)" in text and "![代码](ignore2.png)" in text
        result = _image_conversion(body)
        assert len(result["blocks"]) == 3
        result["first_level_block_ids"] = ["tmp0", "list", "table"]
        result["blocks"].extend([
            {"block_id": "list", "block_type": 12, "children": ["tmp1"]},
            {"block_id": "table", "block_type": 31, "table": {}, "children": ["cell"]},
            {"block_id": "cell", "block_type": 32, "table_cell": {}, "children": ["tmp2"]},
        ])
        return result

    replies.extend([convert, _created_images(3), {"file_token": "a"}, {"file_token": "b"},
                    {"file_token": "c"}, {"document_revision_id": 9}])
    result = FeiShuDocx("Doc1").write_markdown(markdown, image_base_dir=tmp_path, index=0, mode="append")
    assert downloads == [url]
    assert result["document_revision_id"] == 9
    assert result["block_id_relations"] == _created_images(3)["block_id_relations"]
    body = calls[1][3]
    assert body["children_id"] == ["tmp0", "list", "table"] and body["index"] == 0
    tree = {item["block_id"]: item for item in body["descendants"]}
    assert tree["list"]["children"] == ["tmp1"] and tree["cell"]["children"] == ["tmp2"]
    for i, content in enumerate([_PNG, _JPEG, _JPEG]):
        method, path, _, fields, auth = calls[i + 2]
        assert (method, path, auth) == ("POST", _UPLOAD, "Bearer token1")
        assert fields["parent_node"] == f"real{i}".encode()
        assert fields["parent_type"] == b"docx_image"
        assert json.loads(fields["extra"]) == {"drive_route_token": "Doc1"}
        assert fields["file"] == content and int(fields["size"]) == len(content)
    assert calls[5][:2] == ("PATCH", DOC + "/blocks/batch_update")
    assert calls[5][2]["document_revision_id"] == ["8"]
    assert calls[5][3]["requests"] == [
        {"block_id": f"real{i}", "replace_image": {"token": token}}
        for i, token in enumerate("abc")
    ]


def test_image_auth_retry_resends_full_file(http, tmp_path):
    calls, replies, _ = http
    (tmp_path / "x.png").write_bytes(_PNG)
    replies.extend([_image_conversion, _created_images(), (401, {"code": 99991663}),
                    {"file_token": "ok"}, {"document_revision_id": 9}])
    FeiShuDocx("Doc1").write_markdown("![](x.png)", image_base_dir=tmp_path, mode="append")
    assert calls[2][3] == calls[3][3] and calls[3][3]["file"] == _PNG
    assert calls[2][4] == "Bearer token1" and calls[3][4] == "Bearer token2"


def test_image_preflight_before_insert(http, tmp_path, monkeypatch):
    calls, replies, _ = http
    (tmp_path / "bad.png").write_text("<html>not an image</html>")
    (tmp_path / "large.png").write_bytes(_PNG * 3)
    monkeypatch.setattr(_docx_images, "_MAX_BYTES", 30)
    doc = FeiShuDocx("Doc1")
    for path, error in [
        ("../outside.png", ValueError), ("missing.png", FileNotFoundError),
        ("bad.png", ValueError), ("large.png", ValueError),
        ("ftp://example.com/x.png", ValueError),
    ]:
        replies.append(_image_conversion)
        with pytest.raises(error):
            doc.write_markdown(f"![x]({path})", image_base_dir=tmp_path)
    replies.append({"first_level_block_ids": ["a"], "blocks": [{"block_type": 27, "block_id": "a"}]})
    with pytest.raises(FeiShuRequestException, match="未写入"):
        doc.write_markdown("![x](missing.png)")
    assert all(call[1] == ROOT + "/blocks/convert" for call in calls)


def test_readonly_and_disabled_image_upload(http, tmp_path):
    calls, replies, _ = http
    md = "![x](missing.png)"
    with pytest.raises(FeiShuException, match="只读"):
        FeiShuDocx("Doc1", readonly=True).write_markdown(md)
    assert not calls
    replies.extend([{"first_level_block_ids": ["x"], "blocks": [{"block_id": "x", "block_type": 27}]},
                    {"document_revision_id": 8}])
    FeiShuDocx("Doc1").write_markdown(md, image_base_dir=tmp_path, upload_images=False, mode="append")
    assert len(calls) == 2 and calls[0][3]["content"] == md


@pytest.mark.parametrize("failure", ["mapping", "upload", "replace"])
def test_image_failure_after_insert_reports_partial_success(http, tmp_path, failure):
    calls, replies, _ = http
    (tmp_path / "a.png").write_bytes(_PNG)
    replies.extend([_image_conversion, {} if failure == "mapping" else _created_images()])
    if failure == "replace":
        replies.append({"file_token": "token"})
    replies.append((403, {"code": 1770032, "msg": "denied"}))
    with pytest.raises(FeiShuRequestException, match="正文已写入") as exc:
        FeiShuDocx("Doc1").write_markdown("![x](a.png)", image_base_dir=tmp_path, mode="append")
    if failure == "mapping":
        assert len(calls) == 2
    else:
        assert exc.value.code == 1770032


def test_network_image_checks_each_redirect_and_sends_no_credentials(monkeypatch):
    hosts = []
    responses = [
        (302, {"Location": "https://cdn.example.com/ok.jpg"}),
        (200, {}),
        (302, {"Location": "http://127.0.0.1/private"}),
    ]

    def resolve(host, port, **kwargs):
        ip = "127.0.0.1" if host == "127.0.0.1" else "8.8.8.8"
        return [(None, None, None, None, (ip, port))]

    def get(pool, method, url, **kwargs):
        assert pool.host == "8.8.8.8"
        assert set(kwargs["headers"]) == {"Host"} and not kwargs["redirect"]
        hosts.append(kwargs["headers"]["Host"])
        status, headers = responses.pop(0)
        return urllib3.HTTPResponse(body=BytesIO(_JPEG), status=status, headers=headers, preload_content=False)

    monkeypatch.setattr(_docx_images.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(urllib3.HTTPConnectionPool, "urlopen", get)
    assert _docx_images._download("http://example.com/start") == _JPEG
    assert hosts == ["example.com", "cdn.example.com"]
    with pytest.raises(ValueError, match="公网"):
        _docx_images._download("https://example.com/unsafe")
    assert len(hosts) == 3


def test_image_batches_use_previous_revision(http, tmp_path, monkeypatch):
    calls, replies, _ = http
    monkeypatch.setattr(_docx_images.time, "sleep", lambda _: None)
    image = tmp_path / "a.png"
    image.write_bytes(_PNG)
    replies.extend([_image_conversion, _created_images(201)])
    replies.extend({"file_token": str(i)} for i in range(201))
    replies.extend([{"document_revision_id": 9}, {"document_revision_id": 10}])
    md = f"![x]({image.as_uri()})\n\n" * 201
    result = FeiShuDocx("Doc1").write_markdown(md, image_base_dir=tmp_path, mode="append")
    assert result["document_revision_id"] == 10
    assert [len(call[3]["requests"]) for call in calls[-2:]] == [200, 1]
    assert [call[2]["document_revision_id"] for call in calls[-2:]] == [["8"], ["9"]]


def _text(key, kind, field, text, children=(), **style):
    return {
        "block_id": key, "block_type": kind, "children": list(children),
        field: {"style": style, "elements": [{"text_run": {"content": text}}]},
    }


def test_read_markdown_page_order_nested_lists_code_and_table(http):
    calls, replies, _ = http
    roots = ["h", "rich", "a", "b", "o1", "o2", "t", "code", "table", "pic"]
    blocks = [
        _text("Doc1", 1, "page", "周报", roots),
        _text("h", 4, "heading2", "结果"),
        {"block_id": "rich", "block_type": 2, "text": {"elements": [
            {"text_run": {"content": "重点", "text_element_style": {"bold": True}}},
            {"text_run": {"content": "说明", "text_element_style": {
                "link": {"url": "https%3A%2F%2Fexample.com%2Fref"}}}},
        ]}},
        _text("a", 12, "bullet", "父项", ["nested"]),
        _text("nested", 13, "ordered", "子项"),
        _text("b", 12, "bullet", "第二项"),
        _text("o1", 13, "ordered", "开始", sequence="3"),
        _text("o2", 13, "ordered", "结束", sequence="auto"),
        _text("t", 17, "todo", "确认", done=True),
        _text("code", 14, "code", '    print("```")\n', language=49),
        {"block_id": "table", "block_type": 31,
         "table": {"cells": ["c1", "c2", "c3", "c4"], "property": {"column_size": 2, "row_size": 2}}},
        {"block_id": "pic", "block_type": 27, "image": {"token": "file1", "caption": {"content": "图示"}}},
    ]
    for i, value in enumerate(["模块", "状态", "A|B", "通过\n待核对"], 1):
        blocks.append({"block_id": f"c{i}", "block_type": 32, "children": [f"p{i}"], "table_cell": {}})
        blocks.append(_text(f"p{i}", 2, "text", value))
    replies.extend([{"items": blocks[5:][::-1], "has_more": True, "page_token": "more"},
                    {"items": blocks[:5]}])
    md = FeiShuDocx("Doc1", readonly=True).read_markdown(revision_id=9)
    assert md.startswith("# 周报\n\n## 结果\n\n**重点**[说明](https://example.com/ref)")
    assert "- 父项\n  1. 子项\n- 第二项" in md
    assert "3. 开始\n4. 结束\n\n- [x] 确认" in md
    assert '````python\n    print("```")\n````' in md
    assert "| 模块 | 状态 |\n| --- | --- |\n| A\\|B | 通过<br>待核对 |" in md
    assert md.endswith("【图示】\n")
    assert len(calls) == 2 and calls[1][2]["page_token"] == ["more"]
    assert all(c[2]["document_revision_id"] == ["9"] for c in calls)


def test_export_images_download_once_and_reupload(http, tmp_path, monkeypatch):
    calls, replies, _ = http
    monkeypatch.setattr(_docx_images.time, "sleep", lambda _: None)
    items = [_text("Doc1", 1, "page", "报告", ["p1", "p2"]),
             *[{"block_id": key, "block_type": 27, "image": {"token": "file123"}} for key in ["p1", "p2"]]]
    replies.extend([{"items": items}, (401, {"code": 99991663}), _PNG])
    doc = FeiShuDocx("Doc1", readonly=True)
    target = tmp_path / "目录" / "report.md"
    assert doc.export_markdown(target, include_title=False) == target
    assert len(calls) == 3 and calls[2][4] == "Bearer token2"
    assert calls[2][1] == "/open-apis/drive/v1/medias/file123/download"
    image, = (target.parent / "images").iterdir()
    assert image.suffix == ".png" and image.read_bytes() == _PNG
    content = target.read_text(encoding="utf-8")
    ref = f"![图片](images/{image.name})"
    assert content == f"{ref}\n\n{ref}\n"

    replies.extend([_image_conversion, _created_images(2), {"file_token": "a"}, {"file_token": "b"},
                    {"document_revision_id": 9}])
    FeiShuDocx("Doc2").write_markdown(content, image_base_dir=target.parent, mode="append")
    assert [call[3]["file"] for call in calls if call[1] == _UPLOAD] == [_PNG, _PNG]


def test_failed_image_download_keeps_existing_markdown(http, tmp_path):
    _, replies, _ = http
    target = tmp_path / "report.md"
    target.write_text("old", encoding="utf-8")
    items = [_text("Doc1", 1, "page", "标题", ["p"]),
             {"block_id": "p", "block_type": 27, "image": {"token": "file123"}}]
    replies.extend([{"content": "# 标题\n"}, {"items": items},
                    (403, {"code": 1770032, "msg": "denied"}), {"items": items}])
    doc = FeiShuDocx("Doc1")
    with pytest.raises(FeiShuRequestException) as error:
        doc.export_markdown(target)
    assert error.value.code == 1770032
    assert target.read_text(encoding="utf-8") == "old"
    doc.export_markdown(target, download_images=False, source="blocks")
    assert target.read_text(encoding="utf-8") == "# 标题\n\n【图片】\n"


def test_set_title_updates_page_only(http):
    calls, replies, _ = http
    with pytest.raises(FeiShuException, match="只读"):
        FeiShuDocx("Doc1", readonly=True).set_title("周报")
    replies.append({"document_revision_id": 3})
    FeiShuDocx("Doc1").set_title("周报", revision_id=2)
    assert len(calls) == 1 and calls[0][:2] == ("PATCH", DOC + "/blocks/Doc1")
    assert calls[0][2]["document_revision_id"] == ["2"]
    assert calls[0][3] == {"update_text_elements": {"elements": [{"text_run": {"content": "周报"}}]}}


def test_write_markdown_promotes_first_heading_and_preserves_children(http):
    calls, replies, _ = http
    replies.extend([{"first_level_block_ids": ["title", "body"], "blocks": [
        _text("body", 2, "text", "正文"), _text("title", 3, "heading1", "周报", ["child"]),
        _text("child", 2, "text", "说明"),
    ]}, _created_images(0), {"document_revision_id": 9}])
    result = FeiShuDocx("Doc1").write_markdown("# 周报\n\n说明\n\n正文", title_from_heading=True, mode="append")
    assert calls[1][3]["children_id"] == ["child", "body"]
    assert {b["block_id"] for b in calls[1][3]["descendants"]} == {"child", "body"}
    assert calls[2][:2] == ("PATCH", DOC + "/blocks/Doc1")
    assert calls[2][2]["document_revision_id"] == ["8"]
    assert result["document_revision_id"] == 9


def test_markdown_title_validation_and_partial_failure(http):
    calls, replies, _ = http
    doc = FeiShuDocx("Doc1")
    with pytest.raises(ValueError):
        doc.write_markdown("文本", title="", title_from_heading=True)
    with pytest.raises(ValueError):
        doc.set_title("  ")
    assert not calls
    body = {"first_level_block_ids": ["b"], "blocks": [_text("b", 2, "text", "正文")]}
    replies.extend([body, body, {"document_revision_id": 2}, (403, {"code": 1770032})])
    with pytest.raises(ValueError, match="一级标题"):
        doc.write_markdown("正文", title_from_heading=True)
    assert len(calls) == 1
    with pytest.raises(FeiShuRequestException, match="正文已写入") as exc:
        doc.write_markdown("正文", title="指定名称", mode="append")
    assert exc.value.code == 1770032


def test_only_heading_updates_title_without_insert(http):
    calls, replies, _ = http
    replies.extend([{"first_level_block_ids": ["h"], "blocks": [_text("h", 3, "heading1", "周报")]},
                    {"document_revision_id": 2}])
    FeiShuDocx("Doc1").write_markdown("# 周报", title_from_heading=True)
    assert [c[0] for c in calls] == ["POST", "PATCH"]


def _converted_body():
    return {
        "first_level_block_ids": ["tmp0", "tmp1"],
        "blocks": [_text("tmp0", 3, "heading1", "小节"), _text("tmp1", 2, "text", "新正文")],
    }


def _metadata(revision):
    return {"document": {"revision_id": revision, "document_id": "Doc1", "title": "不改标题"}}


def _parent_block(*children, parent="Doc1"):
    return {"block": {"block_id": parent, "children": list(children)}}


def test_markdown_default_overwrites_in_place_and_returns_final_revision(http):
    calls, replies, _ = http
    replies.extend([
        _converted_body(), _metadata(7), _parent_block("old1", "old2"),
        _created_images(2), _parent_block("old1", "old2", "real0", "real1"),
        _metadata(8), {"document_revision_id": 9},
    ])
    doc = FeiShuDocx("https://example.feishu.cn/docx/Doc1")
    result = doc.write_markdown("# 小节\n\n新正文")
    assert result["document_revision_id"] == 9
    assert result["block_id_relations"] == _created_images(2)["block_id_relations"]
    assert doc.document_id == "Doc1"
    assert [call[:2] for call in calls] == [
        ("POST", ROOT + "/blocks/convert"), ("GET", DOC), ("GET", DOC + "/blocks/Doc1"),
        ("POST", DOC + "/blocks/Doc1/descendant"), ("GET", DOC + "/blocks/Doc1"),
        ("GET", DOC), ("DELETE", DOC + "/blocks/Doc1/children/batch_delete"),
    ]
    assert calls[3][3]["index"] == -1
    assert calls[3][2]["document_revision_id"] == ["7"]
    assert calls[-1][2]["document_revision_id"] == ["8"]
    assert calls[-1][3] == {"start_index": 0, "end_index": 2}


def test_markdown_overwrite_empty_body_never_deletes(http):
    calls, replies, _ = http
    replies.extend([_converted_body(), _metadata(7), _parent_block(), _created_images(2)])
    result = FeiShuDocx("Doc1").write_markdown("新正文", mode="overwrite", revision_id=7)
    assert result["document_revision_id"] == 8
    assert not any(call[0] == "DELETE" for call in calls)


def test_markdown_overwrite_only_specified_parent(http):
    calls, replies, _ = http
    old = [f"block{i}" for i in range(501)]
    replies.extend([
        _converted_body(), _metadata(4), _parent_block(*old, parent="P"),
        {"document_revision_id": 5, "children": [{"block_id": "a"}, {"block_id": "b"}]},
        _parent_block(*old, "a", "b", parent="P"), _metadata(5), {"document_revision_id": 6},
    ])
    FeiShuDocx("Doc1").write_markdown("子块", parent_id="P")
    assert calls[3][1] == DOC + "/blocks/P/descendant"
    assert calls[-1][1] == DOC + "/blocks/P/children/batch_delete"
    assert calls[-1][3] == {"start_index": 0, "end_index": len(old)}


def test_markdown_overwrite_images_and_title_before_removing_old_body(http, tmp_path, monkeypatch):
    calls, replies, _ = http
    monkeypatch.setattr(_docx_images.time, "sleep", lambda _: None)
    (tmp_path / "a.png").write_bytes(_PNG)
    replies.extend([
        _image_conversion, _metadata(7), _parent_block("old"), _created_images(),
        {"file_token": "pic"}, {"document_revision_id": 9}, {"document_revision_id": 10},
        _parent_block("old", "real0"), _metadata(10), {"document_revision_id": 11},
    ])
    result = FeiShuDocx("Doc1").write_markdown("![图](a.png)", image_base_dir=tmp_path, title="周报")
    assert result["document_revision_id"] == 11
    edits = [call for call in calls if call[0] in ("PATCH", "DELETE")]
    assert [call[1] for call in edits] == [
        DOC + "/blocks/batch_update", DOC + "/blocks/Doc1", DOC + "/blocks/Doc1/children/batch_delete",
    ]
    assert [call[2]["document_revision_id"] for call in edits] == [["8"], ["9"], ["10"]]


@pytest.mark.parametrize("step", ["create", "image", "title", "ids", "revision", "replay"])
def test_markdown_overwrite_never_deletes_on_earlier_failure(http, tmp_path, step):
    calls, replies, _ = http
    (tmp_path / "x.png").write_bytes(_PNG)
    replies.extend([_image_conversion, _metadata(7), _parent_block("old")])
    error = (403, {"code": 1770032, "msg": "denied"})
    replies.extend({
        "create": [error],
        "image": [_created_images(), error],
        "title": [_created_images(), {"file_token": "a"}, {"document_revision_id": 9}, error],
        "ids": [_created_images(), {"file_token": "a"}, {"document_revision_id": 9},
                _parent_block("other", "real0")],
        "revision": [_created_images(), {"file_token": "a"}, {"document_revision_id": 9},
                     _parent_block("old", "real0"), _metadata(10)],
        "replay": [{"document_revision_id": 7}],
    }[step])
    with pytest.raises(FeiShuRequestException):
        FeiShuDocx("Doc1").write_markdown("![图](x.png)", image_base_dir=tmp_path,
                                         title="周报" if step == "title" else None)
    assert all(call[0] != "DELETE" for call in calls)


def test_overwrite_delete_failure_reports_partial_result_without_retry(http):
    calls, replies, _ = http
    replies.extend([_converted_body(), _metadata(7), _parent_block("old"), _created_images(2),
                    _parent_block("old", "real0", "real1"), _metadata(8),
                    (400, {"code": 1770021, "msg": "too old document"})])
    with pytest.raises(FeiShuRequestException, match="旧正文删除未确认") as exc:
        FeiShuDocx("Doc1").write_markdown("内容")
    assert exc.value.code == 1770021
    assert sum(call[0] == "DELETE" for call in calls) == 1


def test_overwrite_invalid_options_and_stale_revision_fail_before_edit(http):
    calls, replies, _ = http
    doc = FeiShuDocx("Doc1")
    with pytest.raises(ValueError, match="mode"):
        doc.write_markdown("内容", mode="replace-all")
    with pytest.raises(ValueError, match="index"):
        doc.write_markdown("内容", index=0)
    assert not calls
    replies.extend([_converted_body(), _metadata(15)])
    with pytest.raises(FeiShuException, match="当前版本"):
        doc.write_markdown("内容", revision_id=14)
    assert len(calls) == 2 and calls[-1][0] == "GET"


def test_official_markdown_default_and_exact_file_output(http, tmp_path):
    calls, replies, _ = http
    markdown = "# 标题\n\n@张三 **原始内容**\n\n- 项目\n"
    replies.extend([{"content": markdown}, {"content": markdown}, {"content": ""}])
    doc = FeiShuDocx("Doc1", readonly=True)
    assert doc.read_markdown() == markdown
    target = doc.export_markdown(tmp_path / "result.md", download_images=False, source="official")
    assert target.read_bytes() == markdown.encode()
    assert doc.read_markdown() == ""
    assert calls == [("GET", "/open-apis/docs/v1/content", {
        "doc_token": ["Doc1"], "doc_type": ["docx"], "content_type": ["markdown"],
    }, None, "Bearer token1")] * 3


def test_official_markdown_images_keep_format_and_skip_code(http, tmp_path):
    calls, replies, _ = http
    url = "https://example.feishu.cn/file/file123"
    markdown = f"# 原文\n\n@张三\n\n![A]({url})\n\n![B]({url})\n\n`![C]({url})`"
    items = [_text("Doc1", 1, "page", "本地标题", ["a", "b"]),
             *[{"block_id": key, "block_type": 27, "image": {"token": "file123"}} for key in ["a", "b"]]]
    replies.extend([{"content": markdown}, {"items": items}, _PNG])
    target = FeiShuDocx("Doc1").export_markdown(tmp_path / "result.md")
    image, = (tmp_path / "images").iterdir()
    assert target.read_text(encoding="utf-8") == markdown.replace(url, "images/" + image.name, 2)
    assert image.read_bytes() == _PNG
    assert len(calls) == 3 and calls[-1][1] == "/open-apis/drive/v1/medias/file123/download"


def test_official_markdown_missing_image_auto_fallback_only(http, tmp_path):
    calls, replies, _ = http
    items = [_text("Doc1", 1, "page", "报告", ["a"]),
             {"block_id": "a", "block_type": 27, "image": {"token": "file123"}}]
    content = {"content": "# 报告\n\n![图片](https://example.com/file/other)"}
    replies.extend([content, {"items": items}, content, {"items": items}, _PNG])
    doc = FeiShuDocx("Doc1")
    with pytest.raises(FeiShuRequestException, match="图片引用"):
        doc.read_markdown(image_base_dir=tmp_path, source="official")
    assert not (tmp_path / "images").exists()
    md = doc.read_markdown(image_base_dir=tmp_path)
    assert md.startswith("# 报告\n\n![图片](images/")
    assert calls[-1][1] == "/open-apis/drive/v1/medias/file123/download"


@pytest.mark.parametrize("code", [99991672, 2889925])
def test_markdown_scope_or_size_fallback(http, code):
    calls, replies, _ = http
    failed = (403 if code == 99991672 else 500, {"code": code})
    replies.extend([failed, {"items": [_text("Doc1", 1, "page", "本地转换")]}, failed])
    doc = FeiShuDocx("Doc1")
    assert doc.read_markdown() == "# 本地转换\n"
    assert calls[1][1] == DOC + "/blocks"
    with pytest.raises(FeiShuRequestException) as error:
        doc.read_markdown(source="official")
    assert error.value.code == code


def test_markdown_source_validation_and_document_access_error(http):
    calls, replies, _ = http
    doc = FeiShuDocx("Doc1")
    with pytest.raises(ValueError):
        doc.read_markdown(source="invalid")
    with pytest.raises(ValueError):
        doc.read_markdown(source="official", revision_id=3)
    with pytest.raises(ValueError):
        doc.read_markdown(source="official", include_title=False)
    assert not calls
    replies.extend([(403, {"code": 2889902}), {"content": None}])
    with pytest.raises(FeiShuRequestException) as error:
        doc.read_markdown()
    assert error.value.code == 2889902
    with pytest.raises(FeiShuRequestException, match="Markdown 字符串"):
        doc.read_markdown()
    assert len(calls) == 2
