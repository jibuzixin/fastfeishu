"""查找 / 替换条件模型。

对应飞书「查找单元格」「替换单元格」接口的 ``find_condition`` 请求体。
参考：https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/find
"""

from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional


@dataclass
class FindCondition:
    """查找 / 替换的条件。

    .. note::
        ``match_case`` 的语义与字段名直觉相反（官方文档描述为「是否忽略查找字符串的
        大小写」，实测一致）：``True`` 表示**忽略大小写**（``alpha`` 能命中 ``Alpha``），
        ``False`` 才是**区分大小写**。飞书侧默认值为 ``False``（区分大小写），本类与之一致。

    .. note::
        ``include_formulas`` 决定的是**公式单元格按什么内容匹配**（实测结论，与官方
        文档「是否仅搜索单元格公式」的措辞不同）：

        - ``False``（默认）：公式单元格按**计算后的值**匹配，命中时出现在
          ``matched_formula_cells`` 中
        - ``True``：公式单元格按**公式文本**匹配（``=CONCATENATE("hello")`` 命中
          ``hello``，而 ``=H1`` 这类引用不命中）

    :param sheet_range: 查找范围，示例 ``'A1:C100'``（无需带 sheetId，库会自动拼接）
    :param match_case: 是否忽略大小写，默认 ``False``（区分大小写）
    :param match_entire_cell: 是否完全匹配整个单元格，默认 ``False``
        （``False`` 表示包含匹配，例如查找 ``abc`` 能命中 ``abc123``）
    :param search_by_regex: 是否按正则表达式查找，默认 ``False``
    :param include_formulas: 公式单元格按公式文本匹配（``True``）还是按计算值匹配
        （``False``，默认），详见上方说明

    Example:
        >>> condition = FindCondition('A1:C100', match_entire_cell=True)
        >>> sheet.find('hello', condition)
    """

    sheet_range: str
    match_case: bool = False
    match_entire_cell: bool = False
    search_by_regex: bool = False
    include_formulas: bool = False

    def to_dict(self, sheet_id: Optional[str] = None) -> Dict[str, Any]:
        """转换为请求体中的 ``find_condition`` 结构。

        :param sheet_id: 工作表 ID。传入后会拼成 ``sheetId!A1:C100`` 形式，
            这是飞书接口要求的完整 range。不传则只输出范围部分。
        """
        rng = self.sheet_range
        if "!" in rng:
            # sheetId 区分大小写，只把范围部分转成大写
            prefix, _, cells = rng.partition("!")
            rng = f"{prefix}!{cells.upper()}"
        else:
            rng = rng.upper()
            if sheet_id:
                rng = f"{sheet_id}!{rng}"
        return {
            "range": rng,
            "match_case": self.match_case,
            "match_entire_cell": self.match_entire_cell,
            "search_by_regex": self.search_by_regex,
            "include_formulas": self.include_formulas,
        }
