# 设置单元格样式

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models import CellStyle, Font

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 使用 Builder 模式创建样式（推荐）
    style = CellStyle.builder() \
        .font(Font.builder()
              .bold(True)
              .italic(False)
              .font_size("14pt/1.5")
              .build()) \
        .text_decoration(1) \
        .formatter("#,##0.00") \
        .h_align(1) \
        .v_align(1) \
        .fore_color("#000000") \
        .back_color("#ffff00") \
        .border_type("FULL_BORDER") \
        .border_color("#ff0000") \
        .build()

    # 应用样式到范围
    s.set_style("A1:C3", style)

    # 或使用字典直接设置
    s.set_style("A1:C3", {
        "font": {"bold": True, "fontSize": "14pt/1.5"},
        "hAlign": 1,
        "foreColor": "#000000",
        "backColor": "#ffff00",
        "borderType": "FULL_BORDER"
    })

    # 清除样式
    s.set_style("A1:C3", CellStyle.builder().clean(True).build())
```

## 批量设置单元格样式

使用 `set_styles` 可以一次性为多个范围设置不同的样式，比多次调用 `set_style` 更高效。

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models import CellStyle, Font
from fastfeishu.models.cell_style import StyleRangeData
from typing import List

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 方式1：使用字典（推荐，更灵活）
    s.set_styles([
        {
            "ranges": ["A1:E1"],
            "style": CellStyle.builder()
                .font(Font.builder().bold().font_size("14pt/1.5").build())
                .fore_color("#000000")
                .back_color("#e6f2ff")
                .h_align(1)
                .border_type("FULL_BORDER")
                .build()
        },
        {
            "ranges": ["C2:C10", "E2:E10"],
            "style": {
                "foreColor": "#ffffff",
                "backColor": "#ff6b6b",
                "hAlign": 1
            }
        }
    ])

    # 方式2：使用 StyleRangeData 类型（更严格的类型检查）
    # 适合需要 IDE 类型提示和静态类型检查的场景
    header_style = CellStyle.builder() \
        .font(Font.builder().bold().font_size("14pt/1.5").build()) \
        .fore_color("#000000") \
        .back_color("#e6f2ff") \
        .h_align(1) \
        .v_align(1) \
        .border_type("FULL_BORDER") \
        .border_color("#0066cc") \
        .build()

    highlight_style = CellStyle.builder() \
        .fore_color("#ffffff") \
        .back_color("#ff6b6b") \
        .h_align(1) \
        .build()

    # 显式声明类型为 List[StyleRangeData]
    style_data: List[StyleRangeData] = [
        StyleRangeData(
            ranges=["A1:E1"],
            style=header_style
        ),
        StyleRangeData(
            ranges=["C2:C10", "E2:E10"],
            style=highlight_style
        ),
        StyleRangeData(
            ranges=["A2:B10"],
            style={
                "hAlign": 0,
                "borderType": "FULL_BORDER"
            }
        )
    ]
    s.set_styles(style_data)

    # 单个样式应用到多个范围
    common_style = CellStyle.builder() \
        .back_color("#f0f0f0") \
        .border_type("FULL_BORDER") \
        .build()

    s.set_styles([
        StyleRangeData(
            ranges=["A1:C3", "E5:G7", "I9:K11"],
            style=common_style
        )
    ])
```

**使用限制**：
- 单次设置的范围不可超过 **5000 行 × 100 列**
- 在设置边框样式时，单次更新的单元格数量不可超过 **30,000 个**
- 当单元格在多个范围中时，单元格将应用请求体的最后一个样式

**样式属性说明**：

**字体样式 (font)**:
- `bold`: 是否加粗（True/False）
- `italic`: 是否斜体（True/False）
- `fontSize`: 字体大小，格式如 "10pt/1.5"（字号范围 [9,36]pt，行距固定 1.5px）
- `clean`: 是否清除字体格式（True/False）

**文本装饰 (textDecoration)**:
- `0`: 默认样式（无下划线和删除线）
- `1`: 下划线
- `2`: 删除线
- `3`: 下划线和删除线

**数字格式 (formatter)**:
- `"@"`: 纯文本
- `"0"`: 数字（1024）
- `"#,##0"`: 数字千分位（1,024）
- `"#,##0.00"`: 数字千分位+小数点（1,024.56）
- `"0%"`: 百分比（10%）
- `"0.00%"`: 百分比小数点（10.24%）
- `"0.00E+00"`: 科学计数（1.02E+03）
- `"¥#,##0"`: 人民币（¥1,024）
- `"¥#,##0.00"`: 人民币小数点（¥1,024.56）
- `"$#,##0"`: 美元（$1,024）
- `"$#,##0.00"`: 美元小数点（$1,024.56）
- `"yyyy/MM/dd"`: 日期（2017/08/10）
- `"yyyy-MM-dd"`: 日期（2017-08-10）
- `"HH:mm:ss"`: 时间（23:24:25）
- `"yyyy/MM/dd HH:mm:ss"`: 日期时间（2017/08/10 23:24:25）

**对齐方式**:
- 水平对齐 (hAlign): `0`-左对齐, `1`-中对齐, `2`-右对齐
- 垂直对齐 (vAlign): `0`-上对齐, `1`-中对齐, `2`-下对齐

**颜色**:
- `foreColor`: 字体颜色，十六进制格式（如 "#000000"）
- `backColor`: 背景色，十六进制格式（如 "#ffff00"）

**边框**:
- `borderType`: 边框类型
  - `"FULL_BORDER"`: 全边框（四周都有边框）
  - `"OUTER_BORDER"`: 外边框（只有外侧有边框）
  - `"INNER_BORDER"`: 内边框（只有内部有边框）
  - `"NO_BORDER"`: 无边框
  - `"LEFT_BORDER"`: 左边框
  - `"RIGHT_BORDER"`: 右边框
  - `"TOP_BORDER"`: 上边框
  - `"BOTTOM_BORDER"`: 下边框
- `borderColor`: 边框颜色，十六进制格式（如 "#ff0000"）

**其他**:
- `clean`: 是否清除所有格式（True/False，默认 False）
