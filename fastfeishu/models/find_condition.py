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
        ``match_case`` 的实际语义与字段名直觉相反（已用真实接口验证）：
        ``True`` 表示**忽略大小写**（``alpha`` 能命中 ``Alpha``），
        ``False`` 才表示**区分大小写**。本类按飞书原样透传，不做语义翻转。

    :param sheet_range: 查找范围，示例 ``'A1:C100'``（无需带 sheetId，库会自动拼接）
    :param match_case: 大小写匹配开关，默认 ``True``（即忽略大小写）
    :param match_entire_cell: 是否完全匹配整个单元格，默认 ``False``
        （``False`` 表示包含匹配，例如查找 ``abc`` 能命中 ``abc123``）
    :param search_by_regex: 是否按正则表达式查找，默认 ``False``
    :param include_formulas: 是否把公式也纳入查找范围，默认 ``False``

    Example:
        >>> condition = FindCondition('A1:C100', match_entire_cell=True)
        >>> sheet.find('hello', condition)
    """

    sheet_range: str
    match_case: bool = True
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
