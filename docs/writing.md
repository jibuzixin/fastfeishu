# 写入数据

## 写入范围

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 写入单个单元格
    s.write('M2:m2', [['字符串、数字或可序列化对象']])

    # 写入范围
    s.write('a2:Ai33', [
        ['数据1', '数据2'],
        ['数据3', '数据4'],
        # ... 更多行
    ])

    # skip_none：不把 None 写进表格，保留该单元格的原有内容
    # 注意：行/列对齐不变——None 的位置不写、不挪位、不紧凑
    s.write('A2:C2', [[1, None, 3]], skip_none=True)
    # -> 1 写入 A2，3 写入 C2（不是 B2），B2 的原值保留不变
```

> **`skip_none` 语义（所有写方法统一）**：`skip_none=True` 表示**不把 None 值写进飞书表格**，
> 保留 None 位置单元格的既有内容，且**不改变行列对齐**——第 (r,c) 个值仍落在原位置，
> None 的格子直接跳过、不剔除、不紧凑。实现上用 `partition_grid` 把含 None 的网格切成
> 若干"全非 None 矩形"按原位置批量写入。`skip_none=False`（默认）则用 None 覆盖对应单元格。
> 支持 `skip_none` 的方法：`write` / `write_batch` / `write_column` / `append_to_column`
> / `write_row` / `write_row_by_hang_header`。`partition_strategy` 仅在 `skip_none=True` 时生效
> （`'auto'`/`'horizontal'`/`'vertical'`）。

## 批量写入多个范围

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 同时写入多个范围，性能更高
    s.write_batch([
        {"range": "A2:B3", "values": [[1, 2], [3, 4]]},
        {"range": "D2:E3", "values": [[5, 6], [7, 8]]},
    ])

    # skip_none=True：每个范围各自分区，None 位置不写、不紧凑
    s.write_batch([
        {"range": "A2:C2", "values": [[1, None, 3]]},
    ], skip_none=True)
    # -> 1 写入 A2，3 写入 C2，B2 保留原值
```

## 追加数据

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 在已有数据末尾追加数据
    s.append('A10:C15', [[1, 2, 3], [4, 5, 6]])
```

## 插入数据

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 在指定位置上方插入新行并写入数据
    s.insert('A10:C10', [[1, 2, 3]])
```

## 按列名写入（自动新增列）

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 写入单列数据
    s.write_column("自动化", [1, 2, 3, 4, 5, 6, 7, 8])

    # 从指定行开始写入
    s.write_column("自动化", [1, 2, 3, 4, 5, 6, 7, 8], start_row=4)

    # skip_none=True：None 行不写、保留原内容、行对齐不变（不紧凑）
    s.write_column("自动化", [1, None, 3], start_row=2, skip_none=True)
    # -> 1 写入第 2 行，3 写入第 4 行（第 3 行原值保留）
```

## 按列名追加写入列数据（不会自动新建列）

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 追加写入单列数据
    # 假设原列数据是: [1, 4, 5, 6, None, yes, '', None, '', None, None]
    s.append_to_column("自动化", [1, 2, 3])
    # 写入后变为: [1, 4, 5, 6, None, yes, '', None, '', 1, 2, 3]

    # skip_none=True：None 位置不写、行对齐不变（不剔除、不紧凑）
    s.append_to_column("自动化", [1, None, 3], skip_none=True)
    # -> 1 和 3 追加到列尾的原位置，None 的那行不写、不挪位
```

## 按列名写入行（支持字典或二维数组）

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 使用字典写入（支持字典和列表混合）
    s.write_row([
        {'CaseID': 1, '意图类型': '这是什么', '端到端回复': '回复内容'},
        {'CaseID': 2, '意图类型': 'type', '端到端回复': '回复内容2'},
        [3, None, None, "这是什么东西"],  # 支持数组
    ], write_row=4)  # 从第4行开始写入

    # skip_none 参数：控制 None 值处理（默认 True）
    s.write_row([
        {'CaseID': 1, '意图类型': None, '端到端回复': '回复内容'},
        {'CaseID': 2, '意图类型': 'type', '端到端回复': None},
    ], write_row=4, skip_none=True)  # None 不会覆盖原有数据

    # skip_none=False：使用 None 覆盖单元格
    s.write_row([
        {'CaseID': 1, '意图类型': None, '端到端回复': '回复内容'},
    ], write_row=4, skip_none=False)  # None 会覆盖单元格为空

    # partition_strategy 参数：数据分区策略（性能优化，仅在 skip_none=True 时有效）
    # - 'auto'（默认）：自动选择最优策略
    # - 'horizontal'：横向分割
    # - 'vertical'：纵向分割
    s.write_row(data, write_row=4, skip_none=True, partition_strategy='horizontal')
```

## 悬挂表头写入

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 使用自定义表头范围（可指定任意行作为表头）
    s.write_row_by_hang_header(
        hang_header_range='A1:D1',  # 表头范围
        data=[  # 数据（支持字典和列表混合）
            {'CaseID': 1, '意图类型': 'type', '端到端回复': '回复内容'},
            {'CaseID': 2, '意图类型': 'type', '端到端回复': '回复内容2'},
        ],
        write_row=2  # 数据从第2行开始（相对于表头行）
    )

    # skip_none 参数：控制 None 值处理（默认 True）
    s.write_row_by_hang_header(
        hang_header_range='A1:D1',
        data=[
            {'CaseID': 1, '意图类型': None, '端到端回复': '回复内容'},
        ],
        write_row=2,
        skip_none=True  # None 不会覆盖原有数据
    )

    # partition_strategy 参数：数据分区策略（仅在 skip_none=True 时有效）
    s.write_row_by_hang_header(
        hang_header_range='C22:JK22',  # 可以是任意行范围
        data=data,
        write_row=2,
        skip_none=True,
        partition_strategy='auto'  # 'auto'（默认）, 'horizontal', 'vertical'
    )
```

## 写入图片

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 传入本地图片路径
    s.write_image('a2', '本地图片路径.png', '示例图.png')

    # 传入二进制流
    import io
    with open('本地图片路径.png', 'rb') as f:
        img_bytes = f.read()
    s.write_image('a2', img_bytes, '示例图.png')
```
