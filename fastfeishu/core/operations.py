from __future__ import annotations

import os
import sys
import requests

from io import BytesIO
from typing import Any, Dict, List, Literal, Union, Tuple

if sys.version_info >= (3, 11):
    from typing import Self
else:
    from typing_extensions import Self

from fastfeishu.models import SheetProperties, CellStyle, FindCondition
from fastfeishu.models.cell_style import StyleRangeData
from fastfeishu.models.type import FeiShuCellImage, CellTypeConverter, FeiShuCellType
from yarl import URL
from pathlib import Path

from fastfeishu.core import FeiShuRequest
from fastfeishu.core.client import FeiShuClient
from fastfeishu.exceptions.exception import FeiShuException, FeiShuStyleException
from fastfeishu.helpers import match_row_num_by_range, match_col_letter_by_range, base64_image, num_to_excel_col, excel_col_to_num
from fastfeishu.utils.partition_grid import partition_grid


def _parse_cell_ref(ref: str):
    """解析单元格引用，如 ``A1`` → ``(列号 1, 行号 1)``。

    解析失败返回 ``(None, None)``。列号 1-based，行号 1-based。
    """
    ref = ref.strip().upper()
    if not ref:
        return None, None
    col_letters = ""
    row_digits = ""
    for ch in ref:
        if ch.isalpha():
            if row_digits:
                return None, None
            col_letters += ch
        elif ch.isdigit():
            row_digits += ch
        else:
            return None, None
    if not col_letters or not row_digits:
        return None, None
    try:
        col = excel_col_to_num(col_letters)
    except Exception:
        return None, None
    return col, int(row_digits)


class FeiShuSheetOperations:
    """对 FeiShuRequest 类方法做读写入口的前后处理，并返回适合处理的返回值"""

    def __init__(self, link: str, readonly: bool = False, app_id: str = None, app_secret: str = None, *, client: FeiShuClient | None = None):
        """初始化表格操作对象。

        :param link: 飞书表格链接
        :param readonly: 是否只读模式，True 时禁止一切写操作
        :param client: 可复用已有客户端的鉴权，不能与应用凭证同时传入
        :param app_id: 应用 ID，不传则读取环境变量 ``FS_APP_ID``
        :param app_secret: 应用密钥，不传则读取环境变量 ``FS_APP_SECRET``
        """
        self._alter_header = True
        self._header = None
        self._readonly = readonly
        self._request = FeiShuRequest(link, app_id=app_id, app_secret=app_secret, client=client)

    @property
    def header(self) -> List[str]:
        return self.get_header()

    @property
    def link(self) -> str:
        return self._request.link

    @link.setter
    def link(self, value: str) -> None:
        self._request.link = value

    @property
    def sheet_token(self) -> str:
        return self._request.sheet_token

    @sheet_token.setter
    def sheet_token(self, value: str) -> None:
        self._request.sheet_token = value

    @property
    def sheet_id(self) -> str:
        return self._request.sheet_id

    @sheet_id.setter
    def sheet_id(self, value: str) -> None:
        self._request.sheet_id = value

    @property
    def raw_request(self) -> FeiShuRequest:
        return self._request

    def _deny_if_readonly(self) -> None:
        """统一写操作拦截点"""
        if self._readonly:
            raise FeiShuException("当前实例为只读模式，禁止写入操作")

    def get_header(self) -> List[str]:
        """获取表头"""
        if not self._alter_header:
            return self._header
        sheet_info = self.get_sheet_info()
        if sheet_info is None:
            return []
        self._header = self.read(f"A1:{num_to_excel_col(sheet_info['columnCount'])}1")[0]
        self._alter_header = False
        return self._header

    def _detect_header_modification(self, sheet_range: str) -> bool:
        if self._alter_header:
            return True
        start_row, _ = match_row_num_by_range(sheet_range)
        if start_row == "1":
            self._alter_header = True
            return True
        return False

    def is_readonly(self):
        """当前飞书对象是否是只读模式"""
        return self._readonly

    # -------------------------------------- 其他操作 --------------------------------------------
    def get_sheet_metadata(self) -> Dict[str, Any]:
        # request 层 _raise_for_status 已完成 HTTP + 业务 code 校验，直接透传
        return self._request.get_sheet_metadata()

    def get_workbook_title(self) -> Dict[str, Any]:
        return self.get_sheet_metadata()["data"]["properties"]["title"]

    def get_sheet_info(self) -> Dict[str, Any] | None:
        response_json = self._request.get_sheet_info().json()
        for sheet_info in response_json["data"]["sheets"]:
            if sheet_info["sheetId"] == self.sheet_id:
                return sheet_info
        return None

    # -------------------------------------- 写操作 --------------------------------------------
    def _write_grid_skip_none(
        self,
        data_list: List[List[Any]],
        start_row: int,
        start_col_num: int,
        partition_strategy: str = 'auto',
    ) -> None:
        """将二维数据中非 None 的单元格分区后批量写入飞书表格。

        skip_none 的语义：**不把 None 值写进表格**，保留 None 位置单元格的既有内容，
        且**不改变行/列对齐**——第 (r,c) 个值仍落在 (start_row+r, start_col+c)，
        None 的格子直接跳过、不挪位、不紧凑。实现上用 ``partition_grid`` 把含 None
        的网格切成若干"全非 None 的矩形"，每个矩形按原位置转成一个 range 走
        ``write_batch`` 写入。
        """
        rectangles = partition_grid(data_list, strategy=partition_strategy)
        if not rectangles:
            return
        ranges_data = []
        for rect in rectangles:
            top_left = rect['top_left']
            bottom_right = rect['bottom_right']
            values = rect['values']
            rect_start_row = start_row + top_left[0]
            rect_end_row = start_row + bottom_right[0]
            rect_start_col = num_to_excel_col(start_col_num + top_left[1])
            rect_end_col = num_to_excel_col(start_col_num + bottom_right[1])
            range_str = f"{rect_start_col}{rect_start_row}:{rect_end_col}{rect_end_row}"
            # 横向矩形 values 是一维，需转成二维
            if rect['type'] == 'horizontal':
                values = [values]
            ranges_data.append({"range": range_str, "values": values})
        self.write_batch(ranges_data)

    def write(
        self,
        sheet_range: str,
        data_list: List[List[Any]],
        skip_none: bool = False,
        partition_strategy: Literal['horizontal', 'vertical', 'auto'] = 'auto',
    ):
        """
        向单个范围写入数据。单次写入不得超过 5000 行、100 列。

        Args:
            sheet_range: 写入范围，如 'A2:B5'
            data_list: 二维数组
            skip_none: 是否跳过 None 值（默认 False，保持向后兼容）。
                - False: 用 None 覆盖对应单元格（传统行为）
                - True: 不写 None 单元格，保留其原有内容；行/列对齐不变，不紧凑
            partition_strategy: 分区策略，仅在 skip_none=True 时生效
        """
        self._deny_if_readonly()
        if not skip_none:
            self._request.write(sheet_range, data_list)
            self._detect_header_modification(sheet_range)
            return
        # skip_none=True：解析起始行列，分区批量写入
        start_col, _ = match_col_letter_by_range(sheet_range)
        start_row, _ = match_row_num_by_range(sheet_range)
        self._write_grid_skip_none(
            data_list, int(start_row), excel_col_to_num(start_col), partition_strategy
        )
        self._detect_header_modification(sheet_range)

    def write_batch(
        self,
        value_ranges: List[Dict[str, Any]],
        skip_none: bool = False,
        partition_strategy: Literal['horizontal', 'vertical', 'auto'] = 'auto',
    ):
        """
        向多个范围批量写入数据。

        Args:
            value_ranges: 写入数据的列表，每个元素包含 range 和 values 字段
                示例: [
                    {"range": "A2:B5", "values": [[1,2], [3,4], [5,6], [7,8]]},
                    {"range": "D2:E3", "values": [[9,10], [11,12]]}
                ]
            skip_none: 是否跳过 None 值（默认 False）。True 时每个 item 的网格各自
                分区展开为若干无 None 的子矩形，按原位置写入，None 格子不写、不紧凑。
            partition_strategy: 分区策略，仅在 skip_none=True 时生效
        """
        self._deny_if_readonly()
        if not skip_none:
            self._request.write_batch(value_ranges)
            return
        # skip_none=True：把每个范围分区展开，汇总后一次性批量写入
        expanded = []
        for item in value_ranges:
            start_col, _ = match_col_letter_by_range(item["range"])
            start_row, _ = match_row_num_by_range(item["range"])
            sub = self._expand_grid_skip_none(
                item["values"], int(start_row), excel_col_to_num(start_col), partition_strategy
            )
            expanded.extend(sub)
        if expanded:
            self._request.write_batch(expanded)

    def _expand_grid_skip_none(
        self,
        data_list: List[List[Any]],
        start_row: int,
        start_col_num: int,
        partition_strategy: str = 'auto',
    ) -> List[Dict[str, Any]]:
        """``_write_grid_skip_none`` 的不写出版本：只返回 ranges_data，不触发写入。

        供 ``write_batch(skip_none=True)`` 汇总多个范围后一次性写入用。
        """
        rectangles = partition_grid(data_list, strategy=partition_strategy)
        ranges_data = []
        for rect in rectangles:
            top_left = rect['top_left']
            bottom_right = rect['bottom_right']
            values = rect['values']
            range_str = (
                f"{num_to_excel_col(start_col_num + top_left[1])}{start_row + top_left[0]}"
                f":{num_to_excel_col(start_col_num + bottom_right[1])}{start_row + bottom_right[0]}"
            )
            if rect['type'] == 'horizontal':
                values = [values]
            ranges_data.append({"range": range_str, "values": values})
        return ranges_data


        # 检测是否有任何范围修改了表头
        for value_range in value_ranges:
            self._detect_header_modification(value_range["range"])

    def append(self, sheet_range, data_list, insert_data_option="OVERWRITE"):
        self._deny_if_readonly()
        self._request.append(sheet_range, data_list, insert_data_option)
        self._detect_header_modification(sheet_range)

    def insert(self, sheet_range, data_list):
        """在电子表格工作表的指定范围的起始位置上方增加若干行，并在该范围中填充数据。"""
        self._deny_if_readonly()
        self._request.insert(sheet_range, data_list)
        self._detect_header_modification(sheet_range)

    def delete_series(self, start_index: int, end_index: int, major_dimension: Literal["ROWS", "COLUMNS"] = "ROWS") -> int:
        """返回删除行或者列的数量"""
        self._deny_if_readonly()
        del_count = self._request.delete_series(start_index, end_index, major_dimension).json()['data']['delCount']
        if major_dimension == "COLUMNS":
            self._alter_header = True
        return del_count

    def append_series(self, add_count: int, major_dimension: Literal["ROWS", "COLUMNS"] = "ROWS") -> Union[int, str]:
        """
        该接口仅支持在工作表的行末尾或列末尾新增行列。如果是列返回该列的字母索引，如果是行返回总行数。

        Args:
            add_count: 要增加的行列数
            major_dimension: ROWS 或 COLUMNS ，默认 ROWS

        Returns:
            Union[int, str]: 返回列字母索引或者插入后的总行数（最后一行/列）
        """
        self._deny_if_readonly()
        self._request.append_series(add_count, major_dimension)
        if major_dimension.upper() == "ROWS":
            return self.get_sheet_info()["rowCount"]
        else:
            self._alter_header = True
            col_index = len(self.get_header())
            return num_to_excel_col(col_index)

    def insert_series(
        self,
        start_index: int,
        end_index: int,
        major_dimension: Literal["ROWS", "COLUMNS"] = "ROWS",
        inherit_style: Literal["BEFORE", "AFTER", ""] = ''
    ):
        """插入行列的入口方法，控制一些权限操作，所有插入行列高级抽象方法都引用此函数"""
        self._deny_if_readonly()
        self._request.insert_series(start_index, end_index, major_dimension, inherit_style)
        if major_dimension.upper() == "COLUMNS":
            self._alter_header = True

    def _check_merge_range_limits(self, sheet_range: str) -> None:
        """校验合并 / 拆分的范围不超过飞书限制（单次 5000 行、100 列）。

        范围形如 ``A1:B2``（可带 ``sheetId!`` 前缀）。无法解析时跳过校验，
        交由飞书返回错误。
        """
        rng = sheet_range.split("!")[-1] if "!" in sheet_range else sheet_range
        if ":" not in rng:
            return
        start, end = rng.split(":", 1)
        start_col, start_row = _parse_cell_ref(start)
        end_col, end_row = _parse_cell_ref(end)
        if None in (start_col, start_row, end_col, end_row):
            return
        rows = end_row - start_row + 1
        cols = end_col - start_col + 1
        if rows > 5000 or cols > 100:
            raise FeiShuException(
                f"合并 / 拆分的范围过大：本次涉及 {rows} 行 × {cols} 列，"
                f"飞书限制为单次最多 5000 行、100 列。请缩小范围后重试。"
            )

    def merge_cells(
        self,
        sheet_range: str,
        merge_type: Literal["MERGE_ALL", "MERGE_ROWS", "MERGE_COLUMNS"] = "MERGE_ALL",
    ) -> None:
        """
        [合并单元格](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/merge-cells)

        :param sheet_range: 合并范围，示例 ``'A1:B2'``
        :param merge_type: 合并方式

            - ``MERGE_ALL``：全部合并成一个单元格（默认）
            - ``MERGE_ROWS``：按行合并，每行合并成一个单元格
            - ``MERGE_COLUMNS``：按列合并，每列合并成一个单元格

        .. note::
            单次操作范围不可超过 **5000 行、100 列**，超限时本地直接报错。
        """
        self._deny_if_readonly()
        self._check_merge_range_limits(sheet_range)
        self._request.merge_cells(sheet_range, merge_type)

    def unmerge_cells(self, sheet_range: str) -> None:
        """
        [拆分单元格](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/split-cells)

        取消指定范围内的合并单元格。

        :param sheet_range: 拆分范围，示例 ``'A1:B2'``

        .. note::
            单次操作范围不可超过 **5000 行、100 列**，超限时本地直接报错。
        """
        self._deny_if_readonly()
        self._check_merge_range_limits(sheet_range)
        self._request.unmerge_cells(sheet_range)

    def _build_find_condition(self, condition: Union[FindCondition, Dict[str, Any]]) -> Dict[str, Any]:
        """把查找条件统一转换为飞书接口需要的 ``find_condition`` 结构。

        范围会自动补上 ``sheetId!`` 前缀（飞书要求完整 range）。
        """
        if isinstance(condition, FindCondition):
            return condition.to_dict(self.sheet_id)
        if isinstance(condition, dict):
            built = dict(condition)
            rng = built.get("range") or built.pop("sheet_range", None)
            if not rng:
                raise FeiShuException("查找条件缺少 range（查找范围）")
            if "!" in rng:
                # sheetId 区分大小写，只把范围部分转成大写
                prefix, _, cells = rng.partition("!")
                built["range"] = f"{prefix}!{cells.upper()}"
            else:
                built["range"] = f"{self.sheet_id}!{rng.upper()}"
            built.setdefault("match_case", False)
            built.setdefault("match_entire_cell", False)
            built.setdefault("search_by_regex", False)
            built.setdefault("include_formulas", False)
            return built
        raise FeiShuException(
            f"查找条件类型不支持：[ {type(condition).__name__} ]，"
            f"请传入 FindCondition 或 dict"
        )

    def find(
        self,
        find: str,
        condition: Union[FindCondition, Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        [查找单元格](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/find)

        在指定范围内查找符合条件的单元格位置。

        :param find: 要查找的字符串，``search_by_regex=True`` 时填正则表达式
        :param condition: 查找条件，传 :class:`~fastfeishu.models.find_condition.FindCondition`
            或等价的 dict
        :return: 字典，包含以下键

            - ``matched_cells``：命中的单元格地址列表
            - ``matched_formula_cells``：命中的公式单元格地址列表
            - ``rows_count``：命中的行数
        """
        data = self._request.find(find, self._build_find_condition(condition)).json()
        result = data.get("data", {}).get("find_result", {})
        return {
            "matched_cells": result.get("matched_cells", []),
            "matched_formula_cells": result.get("matched_formula_cells", []),
            "rows_count": result.get("rows_count", 0),
        }

    def replace(
        self,
        find: str,
        replacement: str,
        condition: Union[FindCondition, Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        [替换单元格](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/replace)

        在指定范围内查找并替换符合条件的单元格。

        .. note::
            单次最多可替换 5000 个单元格，接口频率限制 20 次/分钟。

        :param find: 要查找的字符串，``search_by_regex=True`` 时填正则表达式
        :param replacement: 替换后的字符串
        :param condition: 查找条件，传 :class:`~fastfeishu.models.find_condition.FindCondition`
            或等价的 dict
        :return: 字典，结构与 :meth:`find` 一致（``matched_cells`` 为被替换的单元格）
        """
        self._deny_if_readonly()
        data = self._request.replace(
            find, replacement, self._build_find_condition(condition)
        ).json()
        result = data.get("data", {}).get("replace_result", {})
        return {
            "matched_cells": result.get("matched_cells", []),
            "matched_formula_cells": result.get("matched_formula_cells", []),
            "rows_count": result.get("rows_count", 0),
        }

    def write_image(self, cell: str, image: Union[str, bytes], image_name="cell.png"):
        """
        [写入图片](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/write-images)

        :param cell: 示例: 'a2', 'B33', 'df56'
        :param image: 可传入一个本地图片的路径或者已经加载好的二进制数据
        :param image_name: 图片名称
        """
        self._deny_if_readonly()
        self._request.write_image(cell, image, image_name)
        self._detect_header_modification(f'{cell}:{cell}')

    def create_sheet(self, title: str, index: int = 0) -> Self:
        """返回新创建的 FeiShuSheet 对象"""
        self._deny_if_readonly()
        new_sheet_id = self._request.create_sheet(title, index).json()["data"]["replies"][0]["addSheet"]["properties"]["sheetId"]
        new_link = str(URL(self.link).update_query(sheet=new_sheet_id))
        return type(self)(new_link)

    def copy(self, title: str) -> Self:
        """复制当前 sheet ，返回新 sheet 对象"""
        new_sheet_id = self._request.copy_sheet(title).json()["data"]["replies"][0]["copySheet"]["properties"]["sheetId"]
        new_link = str(URL(self.link).update_query(sheet=new_sheet_id))
        return type(self)(new_link)

    def update_sheet_properties(self, properties: SheetProperties):
        self._deny_if_readonly()
        self._request.update_sheet_properties(properties)

    # -------------------------------------- 设置样式 --------------------------------------------
    def set_style(self, sheet_range: str, style: Union[CellStyle, Dict[str, Any]]):
        """
        设置单元格样式，支持字体、对齐、边框、颜色等多种样式配置

        [飞书 API 文档](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/set-cell-style)

        Args:
            sheet_range: 单元格范围，如 'A3:C4'
            style: CellStyle 对象或样式字典，支持以下属性：
                - font (dict): 字体相关样式
                    - bold (bool): 是否加粗，默认 false
                    - italic (bool): 是否斜体，默认 false
                    - fontSize (str): 字体大小，如 "10pt/1.5"。10pt 表示字号（取值范围 [9,36]pt），1.5 为行距（固定 1.5px）
                    - clean (bool): 是否清除字体格式，默认 false
                - textDecoration (int): 文本装饰样式
                    - 0: 默认样式，不加下划线和删除线
                    - 1: 下划线
                    - 2: 删除线
                    - 3: 下划线和删除线
                - formatter (str): 数字格式，支持的格式类型：
                    - "@": 纯文本 (text)
                    - "0": 数字 (1024)
                    - "#,##0": 数字(千分位) (1,024)
                    - "#,##0.00": 数字(千分位 小数点) (1,024.56)
                    - "0%": 百分比 (10%)
                    - "0.00%": 百分比(小数点) (10.24%)
                    - "0.00E+00": 科学计数 (1.02E+03)
                    - "¥#,##0": 人民币 (¥1,024)
                    - "¥#,##0.00": 人民币(小数点) (¥1,024.56)
                    - "$#,##0": 美元 ($1,024)
                    - "$#,##0.00": 美元(小数点) ($1,024.56)
                    - "yyyy/MM/dd": 日期 (2017/08/10)
                    - "yyyy-MM-dd": 日期 (2017-08-10)
                    - "HH:mm:ss": 时间 (23:24:25)
                    - "yyyy/MM/dd HH:mm:ss": 日期时间 (2017/08/10 23:24:25)
                - hAlign (int): 水平对齐方式
                    - 0: 左对齐
                    - 1: 中对齐
                    - 2: 右对齐
                - vAlign (int): 垂直对齐方式
                    - 0: 上对齐
                    - 1: 中对齐
                    - 2: 下对齐
                - foreColor (str): 字体颜色，十六进制颜色代码，如 "#000000"
                - backColor (str): 背景颜色，十六进制颜色代码，如 "#ffffff"
                - borderType (str): 边框类型
                    - FULL_BORDER: 全边框，即四周都有边框
                    - OUTER_BORDER: 外边框，只有外侧有边框
                    - INNER_BORDER: 内边框，只有内部有边框
                    - NO_BORDER: 无边框
                    - LEFT_BORDER: 左边框
                    - RIGHT_BORDER: 右边框
                    - TOP_BORDER: 上边框
                    - BOTTOM_BORDER: 下边框
                - borderColor (str): 边框颜色，十六进制颜色代码，如 "#ff0000"
                - clean (bool): 是否清除所有格式，默认 false

        Examples:
            >>> # 使用 Builder 模式创建样式
            >>> style = CellStyle.builder() \\
            ...     .font(Font.builder().bold().font_size("12pt/1.5").build()) \\
            ...     .fore_color("#000000") \\
            ...     .back_color("#ffff00") \\
            ...     .h_align(1) \\
            ...     .border_type("FULL_BORDER") \\
            ...     .build()
            >>> sheet.set_style("A1:C3", style)

            >>> # 使用字典直接设置
            >>> sheet.set_style("A1:C3", {
            ...     "font": {"bold": True, "fontSize": "14pt/1.5"},
            ...     "hAlign": 1,
            ...     "foreColor": "#000000"
            ... })
        """
        self._deny_if_readonly()
        # 如果是 CellStyle 对象，转为字典
        if isinstance(style, CellStyle):
            style = style.to_dict()
        self._request.set_style(sheet_range, style)

    def set_styles(self, data: List[Union[StyleRangeData, Union[CellStyle, Dict[str, Any]]]]):
        """
        批量设置单元格样式，支持为多个范围设置不同的样式。

        [飞书 API 文档](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/batch-set-cell-style)

        Note:
            - 单次设置的范围不可超过 5000 行 × 100 列
            - 在设置边框样式时，单次更新的单元格数量不可超过 30,000 个
            - 当单元格在多个范围中时，单元格将应用请求体的最后一个样式

        Args:
            data: 样式设置数据列表，每个元素包含 ranges 和 style 字段
                - ranges (List[str]): 单元格范围列表，如 ["A1:B2", "C3:D4"]
                - style (Union[CellStyle, Dict[str, Any]]): 样式对象或样式字典

        Examples:
            >>> # 使用 Builder 模式创建样式
            >>> style = CellStyle.builder() \\
            ...     .font(Font.builder().bold().font_size("12pt/1.5").build()) \\
            ...     .fore_color("#000000") \\
            ...     .back_color("#ffff00") \\
            ...     .build()
            >>>
            >>> sheet.set_styles([
            ...     {
            ...         "ranges": ["A1:C3", "E5:G7"],
            ...         "style": style
            ...     },
            ...     {
            ...         "ranges": ["B2:D4"],
            ...         "style": {
            ...             "font": {"bold": True},
            ...             "foreColor": "#ff0000"
            ...         }
            ...     }
            ... ])
        """
        self._deny_if_readonly()

        # 边界检查
        total_cells = 0
        has_border_style = False

        for item in data:
            ranges = item["ranges"]
            style = item["style"]

            # 如果是 CellStyle 对象，转为字典
            if isinstance(style, CellStyle):
                style = style.to_dict()
                item["style"] = style

            # 检查是否有边框样式
            if "borderType" in style and style["borderType"] != "NO_BORDER":
                has_border_style = True

            # 计算每个范围的单元格数量
            for sheet_range in ranges:
                # 解析范围
                start_row_str, end_row_str = match_row_num_by_range(sheet_range)
                start_col_letter, end_col_letter = match_col_letter_by_range(sheet_range)

                start_row = int(start_row_str)
                end_row = int(end_row_str)
                start_col = excel_col_to_num(start_col_letter)
                end_col = excel_col_to_num(end_col_letter)

                rows = abs(end_row - start_row) + 1
                cols = abs(end_col - start_col) + 1

                # 检查单个范围不超过 5000 行 × 100 列
                if rows > 5000:
                    raise FeiShuStyleException(
                        f"范围 '{sheet_range}' 的行数 ({rows}) 超过限制 (5000 行)。"
                        f"请将范围拆分为更小的批次。"
                    )
                if cols > 100:
                    raise FeiShuStyleException(
                        f"范围 '{sheet_range}' 的列数 ({cols}) 超过限制 (100 列)。"
                        f"请将范围拆分为更小的批次。"
                    )

                total_cells += rows * cols

        # 如果有边框样式，检查总单元格数不超过 30,000
        if has_border_style and total_cells > 30000:
            raise FeiShuStyleException(
                f"设置边框样式时，总单元格数 ({total_cells}) 超过限制 (30,000 个)。"
                f"请减少范围或移除边框样式设置。"
            )

        self._request.set_styles_batch_update(data)

    # -------------------------------------- 读操作 --------------------------------------------

    def read(
        self,
        sheet_range: str,
        value_render_option: str="ToString",
        date_time_render_option: str="FormattedString"
    ) -> List[List[Any]]:
        """
        [读取单个范围](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/reading-a-single-range)

        Args:
            sheet_range: 读取表格的范围: 'A2:BC10'
            value_render_option: 指定单元格数据的格式。可选值如下所示。当参数缺省时，默认不进行公式计算，返回公式本身，且单元格为数值格式。

                - ToString: 回纯文本的值（数值类型除外）
                - Formula: 单元格中含有公式时，返回公式本身
                - FormattedValue: 计算并格式化单元格
                - UnformattedValue: 计算但不对单元格进行格式化
            date_time_render_option: 指定数据类型为日期、时间、或时间日期的单元格数据的格式。

                - 若不传值，默认返回浮点数值，整数部分为自 1899 年 12 月 30 日以来的天数；小数部分为该时间占 24 小时的份额。
                  例如：若时间为 1900 年 1 月 1 日中午 12 点，则默认返回 2.5。
                  其中，2 表示 1900 年 1 月 1 日为 1899 年12 月 30 日之后的 2 天；
                  0.5 表示 12 点占 24 小时的二分之一，即 12/24=0.5。
                - 可选值为 FormattedString，此时接口将计算并对日期、时间、或时间日期类型的数据格式化并返回格式化后的字符串，但不会对数字进行格式化。
        """
        response = self._request.read(sheet_range, value_render_option, date_time_render_option)
        return response.json()["data"]["valueRange"]["values"]

    def read_batch(
        self,
        ranges: List[str],
        value_render_option: str = "ToString",
        date_time_render_option: str = "FormattedString"
    ) -> Dict[str, Any]:
        """
        [读取多个范围](https://open.feishu.cn/document/server-docs/docs/sheets-v3/data-operation/reading-multiple-ranges)

        批量读取电子表格中多个指定范围的数据。该接口返回数据的最大限制为 10 MB。

        Args:
            ranges: 要读取的范围列表，例如 ["A1:B2", "D5:E10"]
            value_render_option: 指定单元格数据的格式。可选值如下所示。当参数缺省时，默认不进行公式计算，返回公式本身，且单元格为数值格式。
                - ToString: 返回纯文本的值（数值类型除外）
                - Formula: 单元格中含有公式时，返回公式本身
                - FormattedValue: 计算并格式化单元格
                - UnformattedValue: 计算但不对单元格进行格式化
            date_time_render_option: 指定数据类型为日期、时间、或时间日期的单元格数据的格式。
                - 若不传值，默认返回浮点数值
                - 可选值为 FormattedString，此时接口将计算并对日期、时间、或时间日期类型的数据格式化并返回格式化后的字符串

        Returns:
            包含多个范围数据的字典，格式为:
            {
                "valueRanges": [
                    {"range": "sheet1!A1:B2", "values": [[...], [...]]},
                    {"range": "sheet1!D5:E10", "values": [[...], [...]]}
                ]
            }
        """
        response = self._request.read_batch(ranges, value_render_option, date_time_render_option)
        return response.json()["data"]

    def read_images(self, sheet_range) -> List[List[FeiShuCellType]]:
        """读取 sheet_range 单元格范围的图片信息"""
        response = self._request.read_images(sheet_range)
        values = response.json()["data"]["valueRange"]["values"]

        # 将图片类型转化为对应的实体类
        images = []
        for row in values:
            new_row = []
            for cell in row:
                new_row.append(CellTypeConverter.auto_convert(cell))
            images.append(new_row)
        return images

    # TODO 下载图片应该提取到飞书工具中
    def download_image_to_path(
        self,
        file_token: str,
        save_path: Union[str, Path],
        *,
        extra: str | None = None,
    ) -> Path:
        """
        下载图片并保存到本地路径

        Args:
            file_token: 飞书文件token
            save_path: 保存路径，可以是：

                       - 文件夹路径：自动创建文件夹，使用file_token+扩展名作为文件名
                       - 文件路径：直接保存到指定路径（会自动创建父目录）

        Returns:
            实际保存的文件完整路径
        """
        save_path = Path(save_path)

        # 先下载获取文件名和数据
        filename, data = self._request.download_media_raw(file_token, extra=extra)

        # 判断save_path是文件夹还是文件
        if save_path.suffix:  # 有扩展名，说明是文件路径
            save_path.parent.mkdir(parents=True, exist_ok=True)
            final_path = save_path
        else:
            save_path.mkdir(parents=True, exist_ok=True)
            # 生成文件名：使用file_token + 扩展名
            ext = os.path.splitext(filename)[1] if filename else '.png'
            final_path = save_path / f"{file_token}{ext}"
        # 保存文件
        final_path.write_bytes(data)

        return final_path.resolve()

    def download_image_bytes(
        self,
        file_token: str,
        *,
        extra: str | None = None,
    ) -> Tuple[bytes]:
        """
        下载图片到内存，返回原始字节（推荐用于 OCR、上传、处理）

        Returns:
            返回一个图片的扩展名和二进制数据 `ext, bytes_data = download_image_bytes('***')`
        """
        _, data = self._request.download_media_raw(file_token, extra=extra)
        return data

    def download_image_stream(
        self,
        file_token: str,
        *,
        extra: str | None = None,
    ) -> BytesIO:
        """
        下载图片为内存流（推荐用于 FastAPI 响应、流式上传）
        """
        _, data = self._request.download_media_raw(file_token, extra=extra)
        stream = BytesIO(data)
        stream.name = file_token
        return stream

    def download_image_base64(
        self,
        file_token: str,
        *,
        extra: str | None = None,
        compress: int | None = None,
    ) -> str:
        """
        下载图片并返回 base64 编码字符串。

        :param file_token: 文件 token
        :param extra: 额外 query 参数（同原有方法）
        :param compress: 可选，压缩阈值（单位 MB）。
                        如果图片原始大小 > compress MB，则自动压缩至低于该阈值。
                        为 None 时不压缩，直接返回原图 base64。
        :return: base64 编码的图片字符串（不带 data:image/...;base64, 前缀）
        """
        # 1. 下载原始字节
        _, data = self._request.download_media_raw(file_token, extra=extra)

        # 如果不需要压缩，直接转 base64 返回
        if compress is None:
            return base64_image(data)

        # 2. 计算阈值（MB → bytes）
        threshold_bytes = compress * 1024 * 1024
        if len(data) <= threshold_bytes:
            # 小于阈值，无需压缩
            return base64_image(data)

        # 3. 需要压缩 → 使用 Pillow（可选依赖，仅在此处 lazy import）
        try:
            from PIL import Image
        except ImportError as e:
            raise FeiShuException(
                "图片压缩功能需要安装 Pillow，请执行: pip install \"fastfeishu[image]\""
            ) from e
        img = Image.open(BytesIO(data))
        # 保持原始格式（如果不支持保存的格式会自动转成合理格式）
        img_format = img.format or "JPEG"

        quality = 95  # 初始质量
        compressed_data = data

        while len(compressed_data) > threshold_bytes and quality > 10:
            buffer = BytesIO()
            save_kwargs = {"optimize": True, "quality": quality}
            # WebP 支持 quality，PNG 支持 compression（0-9）
            if img_format == "PNG":
                save_kwargs.pop("quality", None)
                save_kwargs["compress_level"] = 9

            img.save(buffer, format=img_format, **save_kwargs)
            compressed_data = buffer.getvalue()

            quality -= 10  # 逐步降低质量

        # 最终转 base64（用压缩后的数据，而非原始 data）
        return base64_image(compressed_data)
