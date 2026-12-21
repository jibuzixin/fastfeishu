"""用真实的请求编码验证 Drive、Docx 与 Sheets 之间的衔接。"""

import pytest

from fastfeishu.core import FeiShuDocx, FeiShuDrive, FeiShuSheet
from fastfeishu.exceptions.exception import FeiShuException, FeiShuRequestException

pytestmark = pytest.mark.unit
FILES = "/open-apis/drive/v1/files"
DOC = "/open-apis/docx/v1/documents/D"
FOLDER = "https://example.feishu.cn/drive/folder/F/?from=share"
SHEET = {"block_id": "S", "block_type": 30, "sheet": {"token": "Book_tab1"}}


def run(text, **style):
    return {"text_run": {"content": text, "text_element_style": style}}


def test_create_folder_copy_and_replace(http, monkeypatch):
    calls, replies, auth = http
    monkeypatch.setattr("fastfeishu.core.docx.time.sleep", lambda _: None)
    replies.extend([
        {"token": "F", "url": FOLDER},
        {"file": {"token": "D", "url": "https://example.feishu.cn/docx/D"}},
        (400, {"code": 1770020}), {"document": {"revision_id": 1}},
        {"document": {"revision_id": 1}},
        {"items": [{"block_id": "T", "text": {"elements": [run("{project} 完成 {total} 项")]}}]},
        {"document_revision_id": 2},
    ])
    template = FeiShuDocx("Template")
    folder = template.drive.create_folder("报告")
    assert calls[0][3] == {"name": "报告", "folder_token": ""}
    doc = template.copy("周报", folder["url"])
    assert doc.document_id == "D" and template.document_id == "Template"
    assert doc.url == "https://example.feishu.cn/docx/D"
    assert calls[1][:4] == ("POST", FILES + "/Template/copy", {}, {
        "name": "周报", "type": "docx", "folder_token": "F",
    })
    assert calls[2][1] == calls[3][1] == DOC
    assert doc.replace_placeholder(project="A", total=0) == {
        "updated_blocks": 1, "replacements": 2, "document_revision_id": 2,
    }
    assert calls[-1][1] == DOC + "/blocks/batch_update"
    assert calls[-1][3]["requests"][0]["update_text_elements"]["elements"] == [run("A 完成 0 项")]
    assert len(auth) == 1


def test_root_and_copy_error_never_duplicate(http):
    calls, replies, _ = http
    replies.extend([{"token": "Root"}, {"file": {"token": "New"}}, (403, {"code": 1770032})])
    with pytest.raises(FeiShuRequestException, match="副本已创建.*New") as err:
        FeiShuDocx("D").copy("副本")
    assert err.value.code == 1770032
    assert calls[0][1].endswith("root_folder/meta")
    assert calls[1][3]["folder_token"] == "Root"
    assert len(calls) == 3


def test_folder_operations(http):
    calls, replies, _ = http
    folder = {"type": "folder", "token": "Sub"}
    doc = {"type": "docx", "token": "D"}
    replies.extend([
        {"token": "Sub"}, {"files": [doc], "has_more": True, "next_page_token": "next"},
        {"files": [folder]}, {"files": [doc, folder]}, {"document": {"document_id": "D"}},
        {}, {"task_id": "42"}, {"status": "success"}, {"task_id": "43"},
    ])
    drive = FeiShuDrive()
    assert drive.create_folder("子文件夹", FOLDER)["token"] == "Sub"
    assert calls[0][1] == FILES + "/create_folder" and calls[0][3]["folder_token"] == "F"
    assert drive.list_files(FOLDER) == [doc, folder]
    assert calls[2][2] == {"folder_token": ["F"], "page_token": ["next"], "page_size": ["100"]}
    assert drive.list_folders() == [folder] and not calls[3][2]
    report = FeiShuDocx.create("周报", FOLDER, client=drive.client)
    assert calls[4][3]["folder_token"] == "F"
    report.move_to("Sub")
    assert calls[5][1:4] == (FILES + "/D/move", {}, {"type": "docx", "folder_token": "Sub"})
    task = drive.move_folder(FOLDER, "Other")
    assert calls[6][1:4] == (FILES + "/F/move", {}, {"type": "folder", "folder_token": "Other"})
    assert drive.get_task_status(task["task_id"])["status"] == "success"
    assert calls[7][1:3] == (FILES + "/task_check", {"task_id": ["42"]})
    assert drive.delete_folder(FOLDER)["task_id"] == "43"
    assert calls[8][:3] == ("DELETE", FILES + "/F", {"type": ["folder"]})


def test_drive_guardrails(http):
    calls, replies, _ = http
    drive = FeiShuDrive()
    for bad in ["", "../F", "https://example.feishu.cn/wiki/F"]:
        with pytest.raises(ValueError):
            drive.delete_folder(bad)
    with pytest.raises(ValueError):
        drive.create_folder("字" * 86)
    with pytest.raises(ValueError):
        drive.copy_file("D", "Copy", file_type="folder")
    assert not calls
    replies.extend([{"has_more": True, "next_page_token": "repeat"}] * 2)
    with pytest.raises(FeiShuRequestException, match="分页"):
        drive.list_files("F")


def test_template_styles_boundaries_and_tables(http):
    calls, replies, _ = http
    mention = {"mention_user": {"user_id": "ou_test"}}
    replies.extend([
        {"document": {"revision_id": 5}},
        {"items": [
            {"block_id": "D", "page": {"elements": [run("{{ 项目 }} 周报")]}},
            {"block_id": "T", "bullet": {"elements": [
                run("进度 {to", bold=True), run("ta"), run("l}% {unknown}", italic=True),
                mention, run("{{项目}}"), run("{to"), mention, run("tal}"),
            ]}},
            {"block_id": "C", "code": {"elements": [run("{total}")]}},
            SHEET,
        ], "has_more": True, "page_token": "p"},
        {"items": [{"block_id": "cellText", "parent_id": "cell", "text": {"elements": [run("{clear}")]}}]},
        {"document_revision_id": 6},
    ])
    result = FeiShuDocx("D").replace_placeholder({"项目": "{total}", "clear": ""}, total=80)
    assert result["replacements"] == 4 and result["updated_blocks"] == 3
    assert all(c[2]["document_revision_id"] == ["5"] for c in calls[1:])
    updates = calls[-1][3]["requests"]
    assert [x["block_id"] for x in updates] == ["D", "T", "cellText"]
    assert updates[0]["update_text_elements"]["elements"] == [run("{total} 周报")]
    assert updates[1]["update_text_elements"]["elements"] == [
        run("进度 80", bold=True), run("% {unknown}", italic=True),
        mention, run("{total}"), run("{to"), mention, run("tal}"),
    ]
    assert updates[2]["update_text_elements"]["elements"] == [{"text_run": {"content": ""}}]


def test_template_no_change_and_revision_batches(http):
    calls, replies, _ = http
    blocks = [{"block_id": str(i), "heading2": {"elements": [run("{key}")]}} for i in range(201)]
    replies.extend([{"document": {"revision_id": 1}}, {"items": blocks}] * 2)
    doc = FeiShuDocx("D")
    assert doc.replace_placeholder(other="x")["replacements"] == 0
    assert all(c[0] == "GET" for c in calls)
    replies.extend([{"document_revision_id": 3}, {"document_revision_id": 4}])
    assert doc.replace_placeholder(key="v")["updated_blocks"] == 201
    assert [len(c[3]["requests"]) for c in calls[-2:]] == [200, 1]
    assert calls[-1][2]["document_revision_id"] == ["3"]


def test_embedded_sheet_opens_real_tab_and_shares_refresh(http):
    calls, replies, auth = http
    replies.extend([
        {"items": [{"block_type": 31}, SHEET]}, {"block": SHEET},
        (401, {"code": 99991663}), {"valueRange": {"values": [[1]]}}, {},
        {"document": {"revision_id": 5}},
    ])
    doc = FeiShuDocx("D", app_id="app", app_secret="secret")
    assert doc.list_embedded_sheets() == [{"block_id": "S", "spreadsheet_token": "Book", "sheet_id": "tab1"}]
    assert calls[0][2]["with_descendants"] == ["true"]
    sheet = doc.get_embedded_sheet(block_id="S")
    assert isinstance(sheet, FeiShuSheet)
    assert sheet.read("A1:A1") == [[1]]
    assert calls[2][1].endswith("/spreadsheets/Book/values/tab1!A1:A1")
    sheet.write("A1:B1", [["项目", 2]])
    assert calls[4][3]["valueRange"] == {"range": "tab1!A1:B1", "values": [["项目", 2]]}
    doc.get_metadata()
    assert len(auth) == 2 and auth[0] == auth[1]
    assert calls[-1][-1] == "Bearer token2"


def test_embedded_creation_and_block_errors(http):
    calls, replies, _ = http
    doc = FeiShuDocx("D")
    replies.extend([
        {"children": [{"block_id": "S"}]}, {"block": SHEET}, {"block": {"block_type": 31}},
        {"items": []}, {"items": [dict(SHEET, sheet={"token": "wrong"})]},
    ])
    sheet = doc.create_embedded_sheet(2, 4, index=0)
    assert sheet.sheet_id == "tab1" and sheet.sheet_token == "Book"
    assert calls[0][3] == {"index": 0, "children": [
        {"block_type": 30, "sheet": {"row_size": 2, "column_size": 4}},
    ]}
    with pytest.raises(ValueError, match="普通文档表格"):
        doc.get_embedded_sheet(block_id="Table")
    with pytest.raises(IndexError):
        doc.get_embedded_sheet()
    with pytest.raises(FeiShuRequestException, match="sheet.token"):
        doc.get_embedded_sheet()
    with pytest.raises(ValueError):
        doc.create_embedded_sheet(10, 4)


def test_readonly_inheritance(http):
    calls, replies, _ = http
    doc = FeiShuDocx("D", readonly=True)
    for write in [
        lambda: doc.copy("copy"), lambda: doc.move_to("F"), lambda: doc.replace_placeholder(x=1),
        doc.create_embedded_sheet, lambda: doc.drive.create_folder("子目录"),
        lambda: doc.drive.delete_folder("F"), lambda: doc.drive.move_folder("F", "P"),
    ]:
        with pytest.raises(FeiShuException, match="只读"):
            write()
    assert not calls
    replies.extend([{"items": [SHEET], "has_more": True, "page_token": "p"},
                    {"items": [dict(SHEET, sheet={"token": "Book_tab2"})]}])
    sheet = doc.get_embedded_sheet(1)
    assert sheet.sheet_id == "tab2"
    with pytest.raises(FeiShuException, match="只读"):
        sheet.write("A1:A1", [[1]])
    assert len(calls) == 2


def test_bound_folder(http):
    from fastfeishu.core import FeiShuFolder

    calls, replies, auth = http
    replies.extend([{"files": []}, {"files": [{"type": "folder"}]}, {"token": "Sub"},
                    {"document": {"document_id": "D"}}])
    folder = FeiShuFolder(FOLDER)
    assert folder.folder_token == "F"
    assert folder.list_files() == []
    assert folder.list_folders() == [{"type": "folder"}]
    sub = folder.create_folder("报告")
    assert sub.folder_token == "Sub"
    assert sub.create_docx("周报").document_id == "D"
    assert calls[0][2]["folder_token"] == ["F"]
    assert calls[2][3]["folder_token"] == "F"
    assert calls[3][3]["folder_token"] == "Sub"
    assert len(auth) == 1


def test_bound_readonly(http):
    calls, _, _ = http
    doc = FeiShuDocx("D", readonly=True)
    folder = doc.drive.folder(FOLDER)
    with pytest.raises(FeiShuException, match="只读"):
        folder.create_folder("X")
    with pytest.raises(FeiShuException, match="只读"):
        folder.create_docx("X")
    with pytest.raises(FeiShuException, match="只读"):
        doc.create_embedded_sheet(placeholder="{X}")
    assert not calls


MARKER = {"block_id": "M", "text": {"elements": [run("{表", bold=True), run("格}")]}}
HEADING = {"block_id": "H", "heading3": {"elements": [run("本周"), run("进度", bold=True)]}}


def test_sheet_heading_pagination(http):
    calls, replies, _ = http
    replies.extend([{"document": {"revision_id": 7}},
                    {"items": [MARKER], "has_more": True, "page_token": "p"},
                    {"items": [HEADING]}, {"children": [SHEET]}])
    assert FeiShuDocx("D").create_embedded_sheet(parent_id="P", after_heading="本周进度").sheet_id == "tab1"
    assert calls[-1][1] == DOC + "/blocks/P/children"
    assert calls[-1][3]["index"] == 2
    assert all(c[2]["document_revision_id"] == ["7"] for c in calls[1:])


@pytest.mark.parametrize("ids", [["H", "S", "M"], ["H", "S", "other"]])
def test_sheet_marker_check_before_delete(http, ids):
    calls, replies, _ = http
    replies.extend([{"document": {"revision_id": 7}}, {"items": [HEADING, MARKER]},
                    {"children": [SHEET], "document_revision_id": 8},
                    {"document": {"revision_id": 8}}, {"block": {"block_id": "D", "children": ids}}, {}])
    doc = FeiShuDocx("D")
    if ids[-1] == "M":
        assert doc.create_embedded_sheet(placeholder="{表格}").sheet_id == "tab1"
        assert calls[-1][0] == "DELETE"
        assert calls[-1][2]["document_revision_id"] == ["8"]
        assert calls[-1][3] == {"start_index": 2, "end_index": 3}
    else:
        with pytest.raises(FeiShuRequestException, match="表格已插入"):
            doc.create_embedded_sheet(placeholder="{表格}")
        assert all(c[0] != "DELETE" for c in calls)
    assert calls[2][3]["index"] == 1


@pytest.mark.parametrize("params,blocks", [
    ({"after_heading": "本周进度"}, [HEADING, HEADING]),
    ({"placeholder": "{表格}"}, [MARKER, MARKER]),
    ({"placeholder": "{表格}"}, [dict(MARKER, children=["C"])]),
    ({"placeholder": "{表格}"}, [{"text": {"elements": [run("其他文字{表格}")]}}]),
    ({"after_heading": "本周进度", "index": 2}, []),
    ({"after_heading": "本周进度", "placeholder": "{表格}"}, []),
])
def test_bad_sheet_position_never_writes(http, params, blocks):
    calls, replies, _ = http
    replies.extend([{"document": {"revision_id": 7}}, {"items": blocks}])
    with pytest.raises(ValueError):
        FeiShuDocx("D").create_embedded_sheet(**params)
    assert all(c[0] == "GET" for c in calls)


def test_sheet_marker_concurrent_edit(http):
    calls, replies, _ = http
    replies.extend([{"document": {"revision_id": 7}}, {"items": [MARKER]},
                    {"children": [SHEET], "document_revision_id": 8},
                    {"document": {"revision_id": 9}}])
    with pytest.raises(FeiShuRequestException, match="文档版本已变化"):
        FeiShuDocx("D").create_embedded_sheet(placeholder="{表格}")
    assert all(c[0] != "DELETE" for c in calls)


def test_sheet_by_heading_and_outline(http):
    _, replies, _ = http
    second = dict(SHEET, block_id="S2", sheet={"token": "Book_tab2"})
    pages = [{"items": [HEADING, MARKER, SHEET], "has_more": True, "page_token": "next"},
             {"items": [second, {"heading2": {"elements": [run("风险")]}}, SHEET]}]
    replies.extend(pages * 3)
    doc = FeiShuDocx("D")
    assert doc.get_embedded_sheet(heading=" 本周进度 ", index=1).sheet_id == "tab2"
    items = doc.list_embedded_sheets(include_headings=True)
    assert [(i["heading_path"], i["index"], i["section_index"]) for i in items] == [
        (["本周进度"], 0, 0), (["本周进度"], 1, 1), (["风险"], 2, 0)]
    with pytest.raises(IndexError, match="2 张"):
        doc.get_embedded_sheet(heading="本周进度", index=2)


def test_sheet_duplicate_heading_and_path(http):
    _, replies, _ = http
    items = [{"heading1": {"elements": [run("项目A")]}}, HEADING, SHEET,
             {"heading1": {"elements": [run("项目B")]}}, HEADING,
             dict(SHEET, sheet={"token": "Book_tab2"})]
    replies.extend([{"items": items}] * 4)
    doc = FeiShuDocx("D")
    with pytest.raises(ValueError, match="重复"):
        doc.get_embedded_sheet(heading="本周进度")
    assert doc.get_embedded_sheet(heading=["项目B", "本周进度"]).sheet_id == "tab2"
    with pytest.raises(IndexError, match="0 张"):
        doc.get_embedded_sheet(heading="项目A")
    with pytest.raises(ValueError, match="未找到"):
        doc.get_embedded_sheet(heading="进度")
    with pytest.raises(ValueError, match="block_id"):
        doc.get_embedded_sheet(heading="本周进度", block_id="S")
    with pytest.raises(ValueError, match="非空"):
        doc.get_embedded_sheet(heading=" ")


def test_sheet_heading_nested_container_scope(http):
    _, replies, _ = http
    replies.append({"items": [
        {"heading1": {"elements": [run("项目")]}},
        {"block_id": "container", "parent_id": "D", "block_type": 19},
        dict(HEADING, parent_id="container"), dict(SHEET, parent_id="container"),
        dict(SHEET, parent_id="D", sheet={"token": "Book_outer"}),
    ]})
    assert FeiShuDocx("D").get_embedded_sheet(heading="项目").sheet_id == "outer"
