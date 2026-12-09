# 单元格类型

支持写入特殊单元格类型，让单元格内容更丰富：

## 1. 基础类型
```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import TextLink, Email, Formula, PlainText, Number, DateValue
from datetime import date, datetime

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 文本链接
    s.write('a1', [[TextLink('https://example.com', '点击访问')]])

    # 邮箱
    s.write('b1', [[Email('test@example.com')]])

    # 公式
    s.write('c1', [[Formula('=A1+B1')]])

    # 纯文本（显式）
    s.write('d1', [[PlainText('普通文本')]])

    # 数字（显式）
    s.write('e1', [[Number(123.45)]])

    # 日期（使用飞书日期格式）
    # DateValue(44562) 对应 2022-01-01
    s.write('f1', [[DateValue.from_date(date(2024, 3, 15))]])
    s.write('g1', [[DateValue.today()]])       # 今天
    s.write('h1', [[DateValue.now()]])          # 当前日期时间
    s.write('i1', [[DateValue.from_string("2024-03-15")]])
```

## 2. 一个单元格里放多个内容

当单元格的**值是一个 list** 时，飞书会把它渲染成「多内容单元格」：多个链接并排显示，
或者链接与普通文本混排在同一格里。

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import TextLink, PlainText

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 一个单元格里放两个链接（注意是三层）
    s.write('A1:A1', [[
        [
            TextLink('https://example.com/a', '链接A'),
            TextLink('https://example.com/b', '链接B'),
        ],
    ]])

    # 链接与文本混排
    s.write('A2:A2', [[
        [
            PlainText('详情：'),
            TextLink('https://example.com/a', '链接A'),
            PlainText('，备用：'),
            TextLink('https://example.com/b', '链接B'),
        ],
    ]])

    # 普通字符串同样按多内容渲染
    s.write('A3:A3', [[['共 ', '3', ' 个']]])
```

> **注意 range 写法**：飞书要求 range 是完整形式，写 `'A1'` 会报 `90202 range in request is wrong`，
> 单个单元格请写 `'A1:A1'`。

> **注意嵌套层级**：`write` 接受二维数组，**第二层是列**。
> 「一个单元格里放多个内容」意味着**第三层**才是这一格里的多个内容：
>
> - `[[内容1, 内容2]]` → 一行两列，内容1 和内容2 各占一格（不是多内容单元格）
> - `[[[内容1, 内容2]]]` → 一行一列，这一格里有内容1 和 内容2 两个分段
>
> 如果你只有一个 list 变量，最省事的写法就是 `[[urls]]`（`urls` 本身是 list，自动构成三层）。

### 转换规则

| 列表元素 | 转换结果 |
| --- | --- |
| 单元格类型对象（`TextLink` 等） | 调用其 `to_segment()`，如 `TextLink` → `{"type": "url", "link": ..., "text": ...}` |
| `str` | 文本分段 `{"type": "text", "text": 文本}` |
| `dict` | 视为已是分段结构，原样透传 |
| 数字 / 布尔 | 转成文本分段（飞书分段数组里不接受裸数字） |
| `None` | 跳过 |

### 限制

`Formula`（公式）、`MultipleValue`（下拉列表）放进列表会直接报本地 `ValueError`，
请把它们单独写在一个单元格里：

- `Formula`（公式）、`MultipleValue`（下拉列表）

其余类型（文本、链接、邮箱、@人）都可以放进多内容列表：

```python
from fastfeishu.models.type import MentionUser, PlainText, TextLink

mixed = [
    PlainText('负责人：'),
    MentionUser(user_info='ou_xxxxxxxx', text_type='openId'),   # 必须是真实存在的 id
    TextLink('https://example.com/detail', '详情'),
]
s.write('A4:A4', [[mixed]])
```

> @人 / @文档需要填**真实存在**的 id（openId / unionId / 邮箱 / fileToken），
> 用假 id 会报 `invalid email`、`id not found`、`fileToken not found`。

### 带样式的链接与邮箱

`StyledLink` / `StyledEmail` 也可以放进多内容列表，但它们的分段文本拼接结果必须与 `text` 一致
（飞书硬性要求）。库会在**构造时**就校验，避免把无效请求发给飞书：

```python
from fastfeishu.models.type import StyledLink, StyledEmail, SegmentStyle, TextSegment

# 正确：text 缺省时由分段拼接推导
StyledLink(
    link='https://example.com',
    segments=[
        TextSegment('访问', SegmentStyle(bold=True).to_json()),
        TextSegment('页面', SegmentStyle(italic=True).to_json()),
    ],
)

# 错误：text 与分段拼接不一致，构造时即报错
StyledLink(link='https://example.com', text='完全不同的文本',
          segments=[TextSegment('访问'), TextSegment('页面')])

# 邮箱：分段拼接必须等于邮箱地址
StyledEmail(email='test@example.com',
            segments=[TextSegment('test'), TextSegment('@example.com')])
```

更多写法见 [带样式的链接和邮箱](#6-带样式的链接和邮箱)。

## 3. 富文本类型

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import RichText, SegmentStyle, StyleDirector

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 基础用法：构建富文本
    rich = (RichText.builder()
            .add_plain("状态：")
            .add_bold("成功")
            .add_plain("，共")
            .add_colored("100", "#00cc00")
            .add_plain("条")
            .build())
    s.write('a1', [[rich]])

    # 使用预设样式（Director）
    # 注意：带样式文本要用 add_with_style(text, style)，add_plain 只接受一个文本参数
    title = (RichText.builder()
             .add_with_style("报表标题", StyleDirector.title())
             .build())

    warning = (RichText.builder()
               .add_with_style("注意：数据可能不完整", StyleDirector.warning())
               .build())

    # 拼接多个 RichText
    rich1 = RichText.builder().add_plain("Part1").build()
    rich2 = RichText.builder().add_bold("Part2").build()
    combined = (RichText.builder()
                .append_rich(rich1)
                .add_plain(" - ")
                .append_rich(rich2)
                .build())
```

### 2.1 预设样式（StyleDirector）

不想手写样式时，直接用现成预设：

```python
from fastfeishu.models.type import StyleDirector, SegmentStyle

StyleDirector.title()        # 标题：黑色、加粗、24 号
StyleDirector.subtitle()     # 副标题：深灰、加粗、18 号
StyleDirector.body()         # 正文：灰色、12 号
StyleDirector.warning()      # 警告：红色、加粗
StyleDirector.success()      # 成功：绿色、加粗
StyleDirector.info()         # 信息：蓝色
StyleDirector.important()    # 重要：橙色、加粗斜体、14 号
StyleDirector.highlight()    # 高亮：黄色、加粗、16 号
StyleDirector.secondary()    # 次要：灰色、斜体、10 号
StyleDirector.deprecated()   # 废弃：灰色、删除线

# 在预设基础上继续微调（仅 title / warning / success 提供 builder 变体）
warn = StyleDirector.warning_builder().bold(False).build()
```

### 2.2 建造者模式 API 参考

不想用预设时，用 Builder 链式构造。两个入口：`SegmentStyle.builder()` 和 `RichText.builder()`。

**`SegmentStyle.builder()`**

| 方法 | 说明 | 示例 |
| --- | --- | --- |
| `bold(value=True)` | 加粗 | `.bold(True)` |
| `italic(value=True)` | 斜体 | `.italic(True)` |
| `strike_through(value=True)` | 删除线 | `.strike_through(True)` |
| `underline(value=True)` | 下划线 | `.underline(True)` |
| `color(color)` | 前景色 | `.color("#ff0000")` |
| `size(size)` | 字号（9-36） | `.size(20)` |
| `build()` | 构建 `SegmentStyle` | `.build()` |

**`RichText.builder()`**

| 方法 | 说明 | 示例 |
| --- | --- | --- |
| `add_plain(text)` | 追加普通文本 | `.add_plain("文本")` |
| `add_bold(text)` | 追加加粗文本 | `.add_bold("加粗")` |
| `add_italic(text)` | 追加斜体文本 | `.add_italic("斜体")` |
| `add_colored(text, color)` | 追加彩色文本 | `.add_colored("红色", "#ff0000")` |
| `add_with_style(text, style)` | 按 `SegmentStyle` 追加（**第二个参数是 SegmentStyle，不是 Builder**） | `.add_with_style("文本", StyleDirector.title())` |
| `add_text(text, style)` | 带样本文本 | `.add_text("文本", style)` |
| `append_rich(rich)` | 拼接已有 `RichText` | `.append_rich(other)` |
| `append_builder(builder)` | 拼接另一个 Builder | `.append_builder(other_builder)` |
| `extend_segments(segments)` | 批量追加分段 | `.extend_segments(segments)` |
| `build()` | 构建 `RichText` | `.build()` |

**用法选择**：快速开发用 `StyleDirector`；需要微调用 `SegmentStyle.builder()`；混合样本文本用 `RichText.builder()`；要造多个相似样式就把 Builder 复用到最后再 `build()`。

> 忘记 `build()` 会拿到未构建的 Builder 而非 `RichText`，写入前请确认已调用。

## 4. @人和@文档

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import MentionUser, MentionDoc

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # @人（通过邮箱）
    s.write('a1', [[MentionUser(
        user_info='user@example.com',
        text_type='email',
        notify=True
    )]])

    # @文档
    s.write('b1', [[MentionDoc(
        file_token='doc_token',
        obj_type='doc'
    )]])
```

> id 必须是**真实存在**的（邮箱 / openId / unionId / fileToken），
> 假 id 会报 `invalid email`、`id not found`、`fileToken not found`。
>
> @人 也可以和其他内容放进同一个单元格，详见[一个单元格里放多个内容](#2-一个单元格里放多个内容)。

## 5. 下拉列表

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import MultipleValue

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 创建下拉列表
    s.write('a1', [[MultipleValue(['选项A', '选项B', '选项C'])]])

    # 包含布尔值的下拉列表
    s.write('b1', [[MultipleValue([True, False, '待定'])]])
```

## 6. 带样式的链接和邮箱

> 分段文本拼接结果必须与 `text` 一致，这是飞书的硬性要求。
> `StyledLink` 的 `text` 缺省时由分段拼接推导；`StyledEmail` 的分段拼接必须等于邮箱地址。
> 不一致时库会在构造时抛 `ValueError`，不会把无效请求发给飞书。

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import StyledLink, StyledEmail, SegmentStyle, TextSegment

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 带分段样式的链接（text 缺省，由分段拼接推导为 "访问页面"）
    s.write('a1', [[StyledLink(
        link='https://example.com',
        segments=[
            TextSegment("访问", SegmentStyle(bold=True, foreColor="#ff0000").to_json()),
            TextSegment("页面", SegmentStyle(italic=True).to_json())
        ]
    )]])

    # 带样式的邮箱（分段拼接为完整邮箱地址）
    s.write('b1', [[StyledEmail(
        email='test@example.com',
        segments=[
            TextSegment("test", SegmentStyle(bold=True).to_json()),
            TextSegment("@example.com", SegmentStyle(italic=True).to_json())
        ]
    )]])
```

## 7. 自动类型转换

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.type import CellTypeConverter

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 自动识别类型并转换
    cell = CellTypeConverter.auto_convert("https://example.com")  # 返回 NotTextLink
    cell2 = CellTypeConverter.auto_convert("test@example.com")      # 返回 Email
    cell3 = CellTypeConverter.auto_convert("=A1+B1")               # 返回 Formula
    cell4 = CellTypeConverter.auto_convert(123)                   # 返回 123（数字）
    cell5 = CellTypeConverter.auto_convert(True)                    # 返回 PlainText("True")

    # 批量转换列表（返回单元格类型对象）
    data = ["https://example.com", "test@example.com", "=A1+B1", 123]
    cells = CellTypeConverter.from_list(data)

    # 二维表格 → JSON（数字、None 等非文本值会原样透传）
    table = [
        ["https://example.com", "test@example.com"],
        ["=A1+B1", 123]
    ]
    cells_table = CellTypeConverter.from_table_to_json(table)
    s.write('A1:D2', cells_table)

    # 同上，但返回单元格类型对象而非 JSON
    objects = CellTypeConverter.from_table(table)

    # 字典转换（单个 dict，不是 dict 列表）
    row = CellTypeConverter.from_dict({
        "name": "张三",
        "mail": "zhangsan@example.com",
        "link": "https://example.com",
    })
```

### 6.1 转换器 API

| 方法 | 作用 | 输出 | 状态 |
| --- | --- | --- | --- |
| `auto_convert(item, validate_email=True)` | 识别单个值类型 | `FeiShuCellType` 或原值 | ✅ |
| `auto_convert_to_json(item)` | 同上，直接转 JSON | `dict` | ✅ |
| `from_list(data)` | 一维列表批量转换 | `List[FeiShuCellType]` | ✅ |
| `from_list_to_json(data)` | 一维列表转 JSON | `List` |
| `from_dict(data, validate_email=True)` | **单个字典**转换 | `dict` |
| `from_dict_to_json(data)` | 同上，直接转 JSON | `dict` |
| `from_table(table_data, validate_email=True)` | 二维列表转单元格类型 | `List[List[FeiShuCellType]]` |
| `from_table_to_json(table_data)` | 二维列表直接转 JSON | `List[List]` |

> **注意**：数字、布尔、`None` 等非文本值不会被包装成单元格类型，而是原样透传，因此转 JSON 时仍保持 `123` 而非 `{'type': 'number', ...}`。这是预期行为。

---
