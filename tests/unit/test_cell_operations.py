"""
单元格操作（合并 / 拆分 / 查找 / 替换）的单元测试

覆盖 FeiShuRequest 的请求构造，以及 FeiShuSheetOperations 的入口行为
（readonly 保护、返回结构、查找条件拼装）。
"""

import json
import pytest
from unittest.mock import patch, Mock

from fastfeishu.core.request import FeiShuRequest
from fastfeishu.core.operations import FeiShuSheetOperations
from fastfeishu.models import FindCondition
from fastfeishu.exceptions.exception import FeiShuException


def _make_request():
    """构造一个不发真实请求的 FeiShuRequest 实例"""
    req = FeiShuRequest.__new__(FeiShuRequest)
    req.sheet_token = "TestToken123"
    req.sheet_id = "TestSheet456"
    req.tat = "mock_token"
    req._tat_epoch = 0
    req._tat_lock = __import__("threading").Lock()
    return req


def _make_operations(request_mock):
    """构造一个 FeiShuSheetOperations，并把底层 request 替换成 mock"""
    request_mock.sheet_id = "TestSheet456"
    ops = FeiShuSheetOperations.__new__(FeiShuSheetOperations)
    ops._alter_header = True
    ops._header = None
    ops._readonly = False
    ops._request = request_mock
    return ops


def _mock_response(payload):
    resp = Mock()
    resp.status_code = 200
    resp.raise_for_status = Mock()
    resp.url = "https://open.feishu.cn/mock"
    resp.json.return_value = payload
    return resp


@pytest.mark.unit
class TestFindCondition:
    """FindCondition 的构造与序列化"""

    def test_to_dict_without_sheet_id(self):
        cond = FindCondition("A1:C10")
        result = cond.to_dict()

        assert result["range"] == "A1:C10"
        # 飞书侧默认：区分大小写、包含匹配、不用正则、公式按计算值匹配
        assert result["match_case"] is False
        assert result["match_entire_cell"] is False
        assert result["search_by_regex"] is False
        assert result["include_formulas"] is False

    def test_to_dict_with_sheet_id(self):
        cond = FindCondition("a1:c10")
        result = cond.to_dict("SheetXyz")

        assert result["range"] == "SheetXyz!A1:C10"

    def test_to_dict_keeps_existing_sheet_prefix(self):
        cond = FindCondition("SheetXyz!A1:C10")
        result = cond.to_dict("OtherSheet")

        assert result["range"] == "SheetXyz!A1:C10"


@pytest.mark.unit
class TestRequestMergeSplit:
    """FeiShuRequest 合并 / 拆分单元格的请求构造"""

    @patch("fastfeishu.core.request.requests.post")
    def test_merge_cells_body(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success"})

        req = _make_request()
        req.merge_cells("a1:b2")

        url = mock_post.call_args[0][0]
        body = json.loads(mock_post.call_args[1]["data"])

        assert url.endswith("/sheets/v2/spreadsheets/TestToken123/merge_cells")
        assert body == {"range": "TestSheet456!A1:B2", "mergeType": "MERGE_ALL"}

    @patch("fastfeishu.core.request.requests.post")
    def test_merge_cells_custom_type(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success"})

        req = _make_request()
        req.merge_cells("A1:B2", "MERGE_COLUMNS")

        body = json.loads(mock_post.call_args[1]["data"])
        assert body["mergeType"] == "MERGE_COLUMNS"

    @patch("fastfeishu.core.request.requests.post")
    def test_unmerge_cells_body(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success"})

        req = _make_request()
        req.unmerge_cells("a1:b2")

        url = mock_post.call_args[0][0]
        body = json.loads(mock_post.call_args[1]["data"])

        assert url.endswith("/sheets/v2/spreadsheets/TestToken123/unmerge_cells")
        assert body == {"range": "TestSheet456!A1:B2"}


@pytest.mark.unit
class TestRequestFindReplace:
    """FeiShuRequest 查找 / 替换的请求构造"""

    @patch("fastfeishu.core.request.requests.post")
    def test_find_body(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success"})

        req = _make_request()
        condition = FindCondition("A1:C10").to_dict("TestSheet456")
        req.find("hello", condition)

        url = mock_post.call_args[0][0]
        body = json.loads(mock_post.call_args[1]["data"])

        assert url.endswith(
            "/sheets/v3/spreadsheets/TestToken123/sheets/TestSheet456/find"
        )
        assert body["find"] == "hello"
        assert body["find_condition"]["range"] == "TestSheet456!A1:C10"

    @patch("fastfeishu.core.request.requests.post")
    def test_replace_body(self, mock_post):
        mock_post.return_value = _mock_response({"code": 0, "msg": "success"})

        req = _make_request()
        condition = FindCondition("A1:C10").to_dict("TestSheet456")
        req.replace("hello", "world", condition)

        url = mock_post.call_args[0][0]
        body = json.loads(mock_post.call_args[1]["data"])

        assert url.endswith(
            "/sheets/v3/spreadsheets/TestToken123/sheets/TestSheet456/replace"
        )
        assert body["find"] == "hello"
        assert body["replacement"] == "world"


@pytest.mark.unit
class TestOperationsFindReplace:
    """FeiShuSheetOperations 的查找 / 替换入口"""

    def test_find_returns_normalized_result(self):
        request_mock = Mock()
        request_mock.find.return_value = _mock_response({
            "code": 0,
            "data": {
                "find_result": {
                    "matched_cells": ["A1", "B2"],
                    "matched_formula_cells": ["C3"],
                    "rows_count": 2,
                }
            },
        })

        ops = _make_operations(request_mock)
        result = ops.find("hello", FindCondition("A1:C10"))

        assert result == {
            "matched_cells": ["A1", "B2"],
            "matched_formula_cells": ["C3"],
            "rows_count": 2,
        }

    def test_find_accepts_dict_condition(self):
        request_mock = Mock()
        request_mock.find.return_value = _mock_response({"code": 0, "data": {}})

        ops = _make_operations(request_mock)
        result = ops.find("hello", {"range": "A1:C10"})

        condition = request_mock.find.call_args[0][1]
        assert condition["range"] == "TestSheet456!A1:C10"
        assert condition["match_case"] is False
        assert result["matched_cells"] == []

    def test_find_rejects_unsupported_condition(self):
        ops = _make_operations(Mock())

        with pytest.raises(FeiShuException):
            ops.find("hello", "A1:C10")

    def test_replace_normalizes_result(self):
        request_mock = Mock()
        request_mock.replace.return_value = _mock_response({
            "code": 0,
            "data": {
                "replace_result": {
                    "matched_cells": ["A1"],
                    "matched_formula_cells": [],
                    "rows_count": 1,
                }
            },
        })

        ops = _make_operations(request_mock)
        result = ops.replace("hello", "world", FindCondition("A1:C10"))

        assert result["matched_cells"] == ["A1"]
        assert result["rows_count"] == 1

    def test_readonly_blocks_replace(self):
        ops = _make_operations(Mock())
        ops._readonly = True

        with pytest.raises(FeiShuException):
            ops.replace("hello", "world", FindCondition("A1:C10"))

    def test_readonly_allows_find(self):
        request_mock = Mock()
        request_mock.find.return_value = _mock_response({"code": 0, "data": {}})

        ops = _make_operations(request_mock)
        ops._readonly = True
        result = ops.find("hello", FindCondition("A1:C10"))

        assert result["matched_cells"] == []


@pytest.mark.unit
class TestOperationsMergeSplit:
    """FeiShuSheetOperations 合并 / 拆分入口"""

    def test_merge_cells_calls_request(self):
        request_mock = Mock()
        ops = _make_operations(request_mock)

        ops.merge_cells("A1:B2", "MERGE_ROWS")

        request_mock.merge_cells.assert_called_once_with("A1:B2", "MERGE_ROWS")

    def test_unmerge_cells_calls_request(self):
        request_mock = Mock()
        ops = _make_operations(request_mock)

        ops.unmerge_cells("A1:B2")

        request_mock.unmerge_cells.assert_called_once_with("A1:B2")

    def test_readonly_blocks_merge(self):
        ops = _make_operations(Mock())
        ops._readonly = True

        with pytest.raises(FeiShuException):
            ops.merge_cells("A1:B2")

    def test_readonly_blocks_unmerge(self):
        ops = _make_operations(Mock())
        ops._readonly = True

        with pytest.raises(FeiShuException):
            ops.unmerge_cells("A1:B2")


@pytest.mark.unit
class TestMergeRangeLimits:
    """合并 / 拆分的行列上限校验（飞书限制：单次 5000 行、100 列）"""

    def test_rows_limit(self):
        ops = _make_operations(Mock())

        with pytest.raises(FeiShuException) as exc:
            ops.merge_cells("A1:B5001")

        assert "5000" in str(exc.value)

    def test_columns_limit(self):
        ops = _make_operations(Mock())

        with pytest.raises(FeiShuException) as exc:
            ops.merge_cells("A1:CW2")

        assert "100" in str(exc.value)

    def test_within_limits_passes(self):
        request_mock = Mock()
        ops = _make_operations(request_mock)

        ops.merge_cells("A1:B2")
        ops.unmerge_cells("A1:B5000")

        request_mock.merge_cells.assert_called_once_with("A1:B2", "MERGE_ALL")
        request_mock.unmerge_cells.assert_called_once_with("A1:B5000")

    def test_sheet_prefix_is_stripped(self):
        ops = _make_operations(Mock())

        with pytest.raises(FeiShuException):
            ops.merge_cells("TestSheet456!A1:B5001")

    def test_unparsable_range_skips_check(self):
        request_mock = Mock()
        ops = _make_operations(request_mock)

        # 无法解析的范围交给飞书报错，库层不拦截
        ops.merge_cells("A1")

        request_mock.merge_cells.assert_called_once_with("A1", "MERGE_ALL")
