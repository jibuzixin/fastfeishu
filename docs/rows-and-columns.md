# 行列追加

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 在工作表末尾追加5行
    total_rows = s.append_series(5, "ROWS")
    print(f"当前总行数: {total_rows}")

    # 在工作表末尾追加3列，返回新列的字母索引
    new_col_letter = s.append_series(3, "COLUMNS")
    print(f"新列字母索引: {new_col_letter}")
```
