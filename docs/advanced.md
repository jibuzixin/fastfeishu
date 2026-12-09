# 高级操作

## 替换占位符（支持类型保持）

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.utils.feishu_util import FeiShuUtil

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 智能类型替换：
    # 1. 纯占位符（如 {price}）会保持原始类型
    # 2. 混合文本（如 "价格：{price}元"）会转为字符串

    # 示例：假设单元格内容为
    # A1: {name}              -> 纯占位符
    # A2: {age}               -> 纯占位符
    # A3: {price}             -> 纯占位符
    # A4: Hello {name}!       -> 混合文本
    # A5: 价格：{price}元     -> 混合文本

    FeiShuUtil.replace_placeholder(
        sheet=s,
        sheet_range='A1:A5',
        name='张三',
        age=25,           # 数字类型
        price=99.99       # 浮点数类型
    )

    # 替换后结果：
    # A1: 张三                 (字符串)
    # A2: 25                   (数字类型保持)
    # A3: 99.99                (浮点数类型保持)
    # A4: Hello 张三!          (字符串)
    # A5: 价格：99.99元        (字符串)
```

## Sheet属性配置

```python
from fastfeishu.core import FeiShuSheet
from fastfeishu.models.sheet_properties import SheetProperties, Protect

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 配置单元格保护
    protect = Protect.builder() \
        .lock(True) \
        .lock_info('锁定信息') \
        .build()

    # 配置Sheet属性
    properties = SheetProperties.builder() \
        .title('新标题') \
        .index(0) \
        .hidden(False) \
        .frozen_col_count(3) \
        .frozen_row_count(2) \
        .protect(protect) \
        .build()

    s.update_sheet_properties(properties)
```
