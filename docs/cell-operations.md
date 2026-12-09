# 合并 / 拆分 / 查找 / 替换

## 合并与拆分单元格

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 把 A1:B2 合并成一个单元格
    s.merge_cells('A1:B2')

    # 按行合并：A1:B2 中每一行各合并成一个单元格
    s.merge_cells('A1:B2', 'MERGE_ROWS')

    # 按列合并：A1:B2 中每一列各合并成一个单元格
    s.merge_cells('A1:B2', 'MERGE_COLUMNS')

    # 取消合并（拆分单元格）
    s.unmerge_cells('A1:B2')
```

| 参数 | 取值 | 说明 |
| --- | --- | --- |
| `merge_type` | `MERGE_ALL` | 全部合并成一个单元格（默认） |
| | `MERGE_ROWS` | 按行合并，每行合并成一个单元格 |
| | `MERGE_COLUMNS` | 按列合并，每列合并成一个单元格 |

> 单次操作范围不可超过 **5000 行、100 列**，超限时库会在本地直接报错。

## 查找单元格

在指定范围内查找符合条件的单元格位置：

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models import FindCondition

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 基础用法：在 A1:C100 里找包含 "hello" 的单元格
    result = s.find('hello', FindCondition('A1:C100'))
    print(result['matched_cells'])        # ['A1', 'B7']
    print(result['rows_count'])           # 2

    # 整格匹配（只有内容完全等于目标才命中）
    s.find('hello', FindCondition('A1:C100', match_entire_cell=True))

    # 忽略大小写（注意语义，见下方说明）
    s.find('hello', FindCondition('A1:C100', match_case=True))

    # 正则查找
    s.find(r'case-\d+', FindCondition('A1:C100', search_by_regex=True))

    # 也可以直接传 dict
    s.find('hello', {'range': 'A1:C100'})
```

返回结构：

| 键 | 说明 |
| --- | --- |
| `matched_cells` | 命中的单元格地址列表 |
| `matched_formula_cells` | 命中的公式单元格地址列表 |
| `rows_count` | 命中的行数 |

**查找条件的两个反直觉语义**（官方文档措辞与实测有出入，以实测为准）：

| 参数 | 官方描述 | 实测行为 |
| --- | --- | --- |
| `match_case` | 是否**忽略**查找字符串的大小写，默认 `false` | `True` = 忽略大小写，`False` = 区分大小写（默认）。字段名与语义相反 |
| `include_formulas` | 是否**仅搜索**单元格公式，默认 `false` | 决定公式单元格**按公式文本匹配还是按计算值匹配**：<br>`False`（默认）按计算值匹配，命中时出现在 `matched_formula_cells`<br>`True` 按公式文本匹配（`=CONCATENATE("hello")` 能被 `hello` 命中，`=H1` 不能） |

> `range` 指定的范围不可大于实际数据区域，否则飞书报 `1310202`。
> 例如工作表只有 200 行，范围却写到第 201 行就会出错。

## 替换单元格

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models import FindCondition

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 把 A1:C100 中所有包含 "旧名称" 的单元格替换成 "新名称"
    result = s.replace('旧名称', '新名称', FindCondition('A1:C100'))
    print(result['matched_cells'])    # 被替换的单元格
    print(result['rows_count'])       # 替换行数
```

> 单次最多可替换 **5000** 个单元格，接口频率限制为 **20 次/分钟**。
