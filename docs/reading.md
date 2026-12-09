# 读取数据

## 单元格读取、范围读取

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    # 只读模式
    s = FeiShuSheet('飞书链接', readonly=True)

    # 读取单个单元格
    h = s.read('M2:m2')
    print(h)

    # 读取范围
    h = s.read('a2:Ai33')
    print(h)
```

## 获取Sheet标题

```python
s = FeiShuSheet('飞书链接', readonly=True)
print(s.get_title())  # 输出: Sheet名称
```

## 读取原始数据（包含公式）

```python
s = FeiShuSheet('飞书链接', readonly=True)
# 读取原始数据，包括公式计算结果
raw_data = s.read_raw('a2:Ai33')
print(raw_data)
```

## 人类可读方式读取

```python
s = FeiShuSheet('飞书链接', readonly=True)
# 按照人类阅读习惯读取
human_data = s.read_human('a2:Ai33')
print(human_data)
```

## 读取指定列

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接', readonly=True)

    # 根据列名读取整列数据（从第2行开始）
    column_data = s.read_column('CaseID')
    print(column_data)  # [1, 2, 3, 4, ...]

    # 指定读取范围
    column_data = s.read_column('CaseID', start_row=3, end_row=100)
```

## 读取指定行

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接', readonly=True)

    # 读取第2行（默认只读和表头等长的列）
    # 假设表头为 ["姓名", "年龄"]
    row_data = s.read_row(2)
    print(row_data)  # {"姓名": "张三", "年龄": 25}

    # 读取整行（包含表头范围外的列）
    # 超出表头的列使用列字母索引作为键
    row_data_full = s.read_row(2, full_row=True)
    print(row_data_full)  # {"姓名": "张三", "年龄": 25, "C": "备注", "D": "其他"}

    # 读取表头行（第1行）
    # 使用列字母索引作为键
    header_row = s.read_row(1)
    print(header_row)  # {"A": "姓名", "B": "年龄"}

    # 使用 read_raw 读取公式
    row_with_formula = s.read_row(3, read_method=s.read_raw)
    print(row_with_formula)  # {"姓名": "李四", "年龄": "=B2+1"}

    # 当表头某列为None或空字符串时，自动使用列字母索引
    # 假设表头为 ["姓名", None, "", "城市"]
    row_with_none_header = s.read_row(2)
    print(row_with_none_header)  # {"姓名": "张三", "B": 25, "C": "测试", "城市": "北京"}
```

## 批量读取多行

使用 `read_rows` 方法可以一次性读取多个不连续的行，相比多次调用 `read_row` 性能更高（使用飞书批量读取 API）。

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接', readonly=True)

    # 批量读取第2、3、5行（默认只读和表头等长的列）
    # 假设表头为 ["姓名", "年龄", "城市"]
    rows_data = s.read_rows([2, 3, 5])
    print(rows_data)
    # [
    #     {"姓名": "张三", "年龄": 25, "城市": "北京"},
    #     {"姓名": "李四", "年龄": 30, "城市": "上海"},
    #     {"姓名": "王五", "年龄": 28, "城市": "广州"}
    # ]

    # 读取整行（包含表头范围外的列）
    rows_data_full = s.read_rows([2, 3], full_row=True)
    print(rows_data_full)
    # [
    #     {"姓名": "张三", "年龄": 25, "C": "备注1", "D": "其他1"},
    #     {"姓名": "李四", "年龄": 30, "C": "备注2", "D": "其他2"}
    # ]

    # 同时读取表头行和数据行
    rows_with_header = s.read_rows([1, 2, 3])
    # 第1行使用列字母索引，其他行使用表头名称

    # 使用 read_raw 读取公式
    rows_with_formula = s.read_rows([2, 3], read_method=s.read_raw)

    # 注意：该接口返回数据的最大限制为 10 MB
```

## 批量读取多范围

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接', readonly=True)

    # 同时读取多个范围，性能更高
    result = s.read_batch(["A1:C3", "D5:E10"])
    # result["valueRanges"] 包含每个范围的读取结果
```

## 遍历整张表（流式读取）

使用 `iterrows` 方法可以流式读取飞书表格，内存安全，适合处理大型数据集。

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接', readonly=True)

    # 基础用法：默认从第2行开始，每次读取500行，返回字典格式
    for index, row in s.iterrows():
        print(index, row['CaseID'], row['query'], row['预期APIINFO'])

    # 完整参数演示
    for index, row in s.iterrows(
        start_row=5,           # 起始行号（含），默认 2
        end_row=100,           # 结束行号（含），默认 None（读到最后）
        batch_size=1000,       # 每次读取行数，默认 500
        return_type=dict,      # 返回类型：dict 或 list，默认 dict
        columns=None,          # 指定读取的列，默认 None（所有列）
        read_method=s.read_human  # 读取方法引用，默认 read_human
    ):
        print(index, row)

    # 示例1：只读取指定列（节省带宽和内存）
    # 当表格列很多但只需要少数几列时，强烈推荐使用此功能
    for index, row in s.iterrows(columns=['CaseID', 'query']):
        print(index, row['CaseID'], row['query'])
        # 只传输这两列的数据，大幅减少网络流量和内存占用

    # 示例2：使用列字母索引
    for index, row in s.iterrows(columns=['A', 'B', 'D']):
        print(index, row)  # row 是 {'A': val1, 'B': val2, 'D': val3}

    # 示例3：从第1行开始（包含表头），使用列字母索引
    for index, row in s.iterrows(start_row=1, return_type=dict):
        # 当 start_row=1 且 return_type=dict 时，表头使用列字母索引 A, B, C...
        print(index, row['A'], row['B'])  # 第1行会返回 {"A": "姓名", "B": "年龄"}

    # 示例4：返回列表格式（不使用表头映射）
    for index, row in s.iterrows(return_type=list):
        print(index, row[0], row[1])  # 直接使用索引访问

    # 示例5：读取原始数据（公式、带文本链接等）
    for index, row in s.iterrows(read_method=s.read_raw):
        # read_raw 可以获取公式表达式、链接的原始数据
        print(index, row['公式列'])  # 会显示 "=A1+B1" 而不是计算结果

    # 示例6：处理大数据集（指定结束行，优化批次大小）
    for index, row in s.iterrows(
        start_row=2,
        end_row=10000,       # 只处理前1万行
        batch_size=2000,     # 增大批次可以减少API调用次数
        columns=['关键列1', '关键列2']  # 只读需要的列
    ):
        # 处理数据...
        pass
```

**参数说明**：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `start_row` | `int` | `2` | 数据起始行（含），默认跳过表头从第2行开始 |
| `end_row` | `Optional[int]` | `None` | 结束行（含），`None` 表示读到最后一行 |
| `batch_size` | `int` | `500` | 每次读取的行数，根据表格大小可适当调整（范围：100-2000） |
| `return_type` | `Type[Union[List, Dict]]` | `dict` | 返回类型：`dict` 使用列名访问，`list` 使用索引访问 |
| `columns` | `Optional[List[str]]` | `None` | 指定要读取的列（列名或列字母），`None` 表示读取所有列 |
| `read_method` | `Callable` | `None` | 读取方法引用（`read_human`/`read_raw`/`read`），`None` 默认为 `read_human` |

**返回值**：
- 生成器，每次迭代返回 `(行号, 行数据)` 元组
- `行号`：当前行在表格中的实际行号（从1开始）
- `行数据`：根据 `return_type` 返回 `dict` 或 `list`

**使用建议**：
- 处理小数据集（< 1000行）：`batch_size=500`（默认）
- 处理大数据集（> 10000行）：`batch_size=1000-2000`
- **列很多时使用 `columns` 参数**：只读取需要的列，可以大幅减少带宽和内存占用
  - 例如：表格有 50 列，只需要 3 列，使用 `columns` 可减少 94% 的数据传输
- 飞书 API 单次返回限制为 10MB，过大的 `batch_size` 可能触发限制
- 使用 `read_raw` 可以读取公式原始表达式，但解析速度较慢

**性能优化**：
- `columns` 参数会自动优化读取策略：
  - 连续列（如 `['A', 'B', 'C']`）：使用单次读取
  - 离散列（如 `['A', 'D', 'G']`）：使用批量 API 读取多个范围

## 读取图片

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 获取图片信息
    data = s.read_images('a2:a2')
    file_token = data['fileToken']

    # 下载图片到本地
    s.download_image_to_path(file_token, 'tmp_image_1.png')

    # 下载图片为Base64编码
    base64 = s.download_image_base64(file_token, compress=True)  # compress=True 可压缩

    # 下载图片为二进制流
    img_bytes = s.download_image_bytes(file_token)

    # 下载图片为流
    img_stream = s.download_image_stream(file_token)
```

## 读取图片列

```python
from fastfeishu.core import FeiShuSheet

if __name__ == '__main__':
    s = FeiShuSheet('飞书链接')

    # 根据列名读取整列图片（默认从第2行开始）
    # 返回二进制数据列表，如果单元格不包含图片则为 None
    image_list = s.read_image_column('图片列')

    # 指定读取范围（从第3行开始，到第10行结束）
    image_list = s.read_image_column('图片列', start_row=3, end_row=10)

    # 保存图片到本地
    for index, image_bytes in enumerate(image_list):
        if image_bytes is not None:
            with open(f'./image_{index}.png', 'wb') as f:
                f.write(image_bytes)
            print(f"图片 {index} 写入成功")
```
