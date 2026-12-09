"""
单元格类型的单元测试

测试特殊单元格类型（TextLink, Email, Formula等）。
"""

import pytest
from fastfeishu.models.type import TextLink, NotTextLink, Email, Formula


@pytest.mark.unit
class TestCellTypes:
    """单元格类型测试"""

    def test_text_link_creation(self):
        """测试创建文本链接"""
        link = TextLink("https://example.com", "示例链接").to_json()

        assert link['link'] == "https://example.com"
        assert link['text'] == "示例链接"
        assert link['type'] == "url"

    def test_email_creation(self):
        """测试创建邮箱类型"""
        email = Email("test@example.com")

        assert email.text == "test@example.com"

    def test_formula_creation(self):
        """测试创建公式"""
        formula = Formula("=SUM(A1:A10)").to_json()

        assert formula['text'] == "=SUM(A1:A10)"
        assert formula['type'] == "formula"

    def test_text_link_with_chinese(self):
        """测试包含中文的文本链接"""
        link = TextLink("https://example.com/中文路径", "中文链接")

        assert link.link == "https://example.com/中文路径"
        assert link.text == "中文链接"

    def test_formula_with_complex_expression(self):
        """测试复杂公式"""
        formula = Formula("=IF(A1>10, SUM(B1:B10), AVERAGE(C1:C10))").to_json()

        assert "IF" in formula['text']
        assert "SUM" in formula['text']
        assert "AVERAGE" in formula['text']


@pytest.mark.unit
class TestCellTypeConverter:
    """批量类型转换测试"""

    def test_auto_convert_recognizes_types(self):
        """自动识别文本类型"""
        from fastfeishu.models.type import CellTypeConverter

        assert isinstance(CellTypeConverter.auto_convert("=A1+B1"), Formula)
        assert isinstance(CellTypeConverter.auto_convert("https://example.com"), NotTextLink)
        assert isinstance(CellTypeConverter.auto_convert("test@example.com"), Email)

    def test_auto_convert_passes_through_primitives(self):
        """数字/布尔/None 原样返回，不会被包装成单元格类型"""
        from fastfeishu.models.type import CellTypeConverter

        assert CellTypeConverter.auto_convert(123) == 123
        assert CellTypeConverter.auto_convert(1.5) == 1.5
        assert CellTypeConverter.auto_convert(None) is None

    def test_auto_convert_to_json_handles_primitives(self):
        """回归：非单元格类型不应因缺少 to_json() 而崩溃"""
        from fastfeishu.models.type import CellTypeConverter

        assert CellTypeConverter.auto_convert_to_json("=A1+B1")['type'] == 'formula'
        assert CellTypeConverter.auto_convert_to_json(123) == 123
        assert CellTypeConverter.auto_convert_to_json(None) is None

    def test_from_table_returns_cell_types(self):
        """回归：from_table 不应调用不存在的 from_list_to_type"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.from_table([["=A1+B1", "test@example.com"]])

        assert isinstance(result[0][0], Formula)
        assert isinstance(result[0][1], Email)

    def test_from_table_to_json_returns_json(self):
        """回归：from_table_to_json 必须返回 JSON 而非单元格对象"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.from_table_to_json([["=A1+B1", 123]])

        assert result[0][0]['type'] == 'formula'
        assert result[0][1] == 123

    def test_from_list_to_json_with_numbers(self):
        """回归：含裸数字的列表转 JSON 不应抛 AttributeError"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.from_list_to_json(["=A1+B1", 123, None])

        assert result[0]['type'] == 'formula'
        assert result[1] == 123
        assert result[2] is None

    def test_from_dict_single_mapping(self):
        """from_dict 接收单个 dict"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.from_dict({"formula": "=A1+B1", "num": 5})

        assert isinstance(result["formula"], Formula)
        assert result["num"] == 5

    def test_validate_email_disabled(self):
        """关闭邮箱校验时不识别为 Email"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.auto_convert("not-an-email", validate_email=False)

        assert not isinstance(result, Email)


@pytest.mark.unit
class TestToSegments:
    """富文本分段数组转换测试（一个单元格里放多个内容）"""

    def test_list_of_text_links(self):
        """用户场景：list[TextLink] → 分段数组"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.to_segments([
            TextLink("https://a.example.com", "链接A"),
            TextLink("https://b.example.com", "链接B"),
        ])

        assert result == [
            {"type": "url", "link": "https://a.example.com", "text": "链接A"},
            {"type": "url", "link": "https://b.example.com", "text": "链接B"},
        ]

    def test_mixed_text_and_link(self):
        """文本与链接混排"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.to_segments([
            "详情：",
            TextLink("https://a.example.com", "链接A"),
        ])

        assert result[0] == {"type": "text", "text": "详情："}
        assert result[1]["type"] == "url"

    def test_plain_string_becomes_text_segment(self):
        """纯字符串转文本分段"""
        from fastfeishu.models.type import CellTypeConverter

        assert CellTypeConverter.to_segments(["你好"]) == [{"type": "text", "text": "你好"}]

    def test_numbers_become_text_segments(self):
        """裸数字转文本分段（飞书分段数组不接受裸数字）"""
        from fastfeishu.models.type import CellTypeConverter

        assert CellTypeConverter.to_segments([1, 2.5]) == [
            {"type": "text", "text": "1"},
            {"type": "text", "text": "2.5"},
        ]

    def test_none_is_skipped(self):
        """None 跳过不产生分段"""
        from fastfeishu.models.type import CellTypeConverter

        assert CellTypeConverter.to_segments([None, "a"]) == [{"type": "text", "text": "a"}]

    def test_dict_passthrough(self):
        """dict 视为已是分段结构，原样透传"""
        from fastfeishu.models.type import CellTypeConverter

        raw = {"type": "text", "text": "原始"}
        assert CellTypeConverter.to_segments([raw]) == [raw]

    def test_email_becomes_url_segment(self):
        """邮箱在分段数组里用 url 分段承载"""
        from fastfeishu.models.type import CellTypeConverter

        result = CellTypeConverter.to_segments([Email("test@example.com")])

        assert result == [{"type": "url", "text": "test@example.com"}]

    def test_formula_raises_clear_error(self):
        """公式不能放进分段数组，本地给出清晰报错"""
        from fastfeishu.models.type import CellTypeConverter

        with pytest.raises(ValueError, match="公式"):
            CellTypeConverter.to_segments([Formula("=A1")])

    def test_multiple_value_raises_clear_error(self):
        """下拉列表不能放进分段数组，本地给出清晰报错"""
        from fastfeishu.models.type import CellTypeConverter, MultipleValue

        with pytest.raises(ValueError, match="下拉列表"):
            CellTypeConverter.to_segments([MultipleValue(["A", "B"])])


@pytest.mark.unit
class TestStyledLinkConsistency:
    """带样式链接/邮箱的 text 与 texts 一致性（飞书要求两者匹配）"""

    def test_styled_link_text_must_match_segments(self):
        """text 与分段拼接不一致时报错"""
        from fastfeishu.models.type import StyledLink, TextSegment

        with pytest.raises(ValueError, match="一致"):
            StyledLink(
                link="https://example.com",
                text="完全不同的文本",
                segments=[TextSegment("访问"), TextSegment("页面")],
            )

    def test_styled_link_text_derived_from_segments(self):
        """text 缺省时由分段拼接推导"""
        from fastfeishu.models.type import StyledLink, TextSegment

        result = StyledLink(
            link="https://example.com",
            segments=[TextSegment("访问"), TextSegment("页面")],
        ).to_json()

        assert result["text"] == "访问页面"

    def test_styled_email_segments_must_match_email(self):
        """邮箱分段拼接必须等于邮箱地址"""
        from fastfeishu.models.type import StyledEmail, TextSegment

        with pytest.raises(ValueError, match="不一致"):
            StyledEmail(
                email="test@example.com",
                segments=[TextSegment("联系"), TextSegment("我们")],
            )
