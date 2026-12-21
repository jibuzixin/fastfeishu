"""只改动命中的富文本片段，保留原有的块结构。"""

from __future__ import annotations

import re
from itertools import groupby
from typing import Iterable

_FIELDS = ("page", "text", "bullet", "ordered", "quote", "todo", *(f"heading{i}" for i in range(1, 10)))
_KEY = r"[\w.-]+"
_PLACEHOLDER = re.compile(r"(?<!\{)(?:\{\{\s*(" + _KEY + r")\s*\}\}|\{(" + _KEY + r")\})(?!\})")


def _replace_runs(runs: list[dict], values: dict[str, str]) -> tuple[list[dict], int]:
    # 占位符可能被飞书按样式拆开。先按原文定位，再把替换值放在起始片段中。
    text = "".join(item["text_run"]["content"] for item in runs)
    matches = []
    for match in _PLACEHOLDER.finditer(text):
        key = match[1] or match[2]
        if key in values and match[0] != values[key]:
            matches.append((match.start(), match.end(), values[key]))
    if not matches:
        return runs, 0

    result = []
    offset = consumed = index = 0
    for item in runs:
        run = item["text_run"]
        end = offset + len(run["content"])
        cursor = max(consumed, offset)
        parts = []
        while index < len(matches) and matches[index][0] < end:
            start, consumed, replacement = matches[index]
            parts.extend((text[cursor:start], replacement))
            cursor = consumed
            index += 1
        parts.append(text[cursor:end])
        content = "".join(parts)
        if content:
            result.append({**item, "text_run": {**run, "content": content}})
        offset = end
    return result, len(matches)


def template_updates(blocks: Iterable[dict], values: dict) -> tuple[list[dict], int]:
    """生成更新请求。跳过代码块，不跨越块或行内的 @、公式等对象。"""
    if any(not isinstance(key, str) or not re.fullmatch(_KEY, key) for key in values):
        raise ValueError("占位符名称只能包含文字、数字、下划线、点和连字符")
    values = {key: str(value) for key, value in values.items()}
    requests = []
    total = 0
    for block in blocks:
        field = next((block[name] for name in _FIELDS if block.get(name)), None)
        if not field:
            continue
        elements = field.get("elements") or []
        updated = []
        count = 0
        for is_text, group in groupby(elements, key=lambda item: "text_run" in item):
            if is_text:
                runs, replaced = _replace_runs(list(group), values)
                updated.extend(runs)
                count += replaced
            else:
                updated.extend(group)
        if count and updated != elements:
            total += count
            requests.append({
                "block_id": block["block_id"],
                "update_text_elements": {"elements": updated or [{"text_run": {"content": ""}}]},
            })
    return requests, total
