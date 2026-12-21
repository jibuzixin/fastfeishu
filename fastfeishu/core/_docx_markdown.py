"""按飞书块树的顺序生成 Markdown，渲染过程不修改远端文档。"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Callable, Iterable
from urllib.parse import quote, unquote, urlsplit

from fastfeishu.exceptions.exception import FeiShuRequestException

# 飞书 TextStyle.language 枚举。未知语言仍用围栏保留代码内容。
_LANGUAGES = dict(enumerate("""
text abap ada apache apex asm bash csharp cpp c cobol css coffeescript d dart
delphi django dockerfile erlang fortran foxpro go groovy html htmlbars http
haskell json java javascript julia kotlin latex lisp logo lua matlab makefile
markdown nginx objective-c openedgeabl php perl postscript powershell prolog
protobuf python r rpg ruby rust sas scss sql scala scheme scratch shell swift
thrift typescript vbscript vb xml yaml cmake diff gherkin graphql glsl properties
solidity toml
""".split(), 1))


def _ticks(text: str, minimum: int) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(minimum, longest + 1)


def _escape(text: str) -> str:
    text = re.sub(r"([\\`*\[\]<>~])", r"\\\1", text)
    return re.sub(r"(?<!\w)_|_(?!\w)", r"\\_", text)


def _run(text: str, style: dict) -> str:
    if not text.strip():
        return text
    value = text.strip()
    if style.get("inline_code"):
        ticks = _ticks(value, 1)
        pad = " " if value.startswith("`") or value.endswith("`") else ""
        value = ticks + pad + value + pad + ticks
    else:
        value = _escape(value)
    for name, marker in (("bold", "**"), ("italic", "*"), ("strikethrough", "~~")):
        if style.get(name):
            value = marker + value + marker
    url = (style.get("link") or {}).get("url")
    if url:
        if "://" not in url:
            url = unquote(url)
        if urlsplit(url).scheme.lower() in ("https", "http", "mailto"):
            value = f"[{value}]({quote(url, safe=':/%?&=+#@,;')})"
    return text[:len(text) - len(text.lstrip())] + value + text[len(text.rstrip()):]


def text_content(field: dict, *, plain: bool = False) -> str:
    parts = []
    for element in field.get("elements") or []:
        if "text_run" in element:
            run = element["text_run"]
            text = run.get("content", "")
            parts.append(text if plain else _run(text, run.get("text_element_style") or {}))
        elif "equation" in element:
            parts.append("$" + element["equation"].get("content", "") + "$")
        elif "mention_doc" in element:
            parts.append("@" + element["mention_doc"].get("title", "文档"))
        elif "mention_user" in element:
            parts.append("@" + element["mention_user"].get("user_id", "用户"))
    return "".join(parts)


class MarkdownRenderer:
    def __init__(
        self, blocks: Iterable[dict], download: Callable[[str], str] | None = None,
    ):
        self.blocks = {}
        self.by_parent = defaultdict(list)
        self.download = download
        self.active = set()
        for block in blocks:
            key = block["block_id"]
            self.blocks[key] = block
            self.by_parent[block.get("parent_id")].append(key)

    def _children(self, block: dict) -> list[str]:
        return block.get("children") or self.by_parent.get(block["block_id"], [])

    def render(self, document_id: str, include_title: bool) -> str:
        page = self.blocks.get(document_id)
        if not page or page.get("block_type") != 1:
            raise FeiShuRequestException("缺少文档根块，无法确定正文顺序")
        title = text_content(page.get("page") or {}).strip() if include_title else ""
        body = self._siblings(self._children(page))
        result = "\n\n".join(part for part in (f"# {title}" if title else "", body) if part)
        return result.rstrip("\n") + "\n" if result else ""

    def _siblings(self, ids: list[str]) -> str:
        parts = []
        previous = None
        number = 0
        for key in ids:
            if key not in self.blocks or key in self.active:
                raise FeiShuRequestException("文档块缺失或存在循环引用，请重新读取文档")
            block = self.blocks[key]
            kind = block["block_type"]
            if kind == 13:
                seq = str((block["ordered"].get("style") or {}).get("sequence", "auto"))
                number = int(seq) if seq.isdigit() else number + 1
            else:
                number = 0
            self.active.add(key)
            value = self._block(block, number)
            self.active.remove(key)
            if value:
                if parts:
                    parts.append("\n" if kind == previous and kind in (12, 13, 17) else "\n\n")
                parts.append(value)
            previous = kind
        return "".join(parts)

    def _block(self, block: dict, number: int) -> str:
        kind = block["block_type"]
        children = self._children(block)
        if kind == 31:
            return self._table(block["table"], children)
        if kind == 14:
            code = block["code"]
            value = text_content(code, plain=True).removesuffix("\n")
            language = _LANGUAGES.get((code.get("style") or {}).get("language"), "")
            fence = _ticks(value, 3)
            return f"{fence}{language}\n{value}\n{fence}"
        if kind == 27:
            image = block["image"]
            label = _escape((image.get("caption") or {}).get("content") or "图片")
            token = image.get("token")
            if self.download and token:
                return f"![{label}]({self.download(token)})"
            return f"【{label}】"
        if kind == 22:
            return "---"

        nested = self._siblings(children)
        if kind in (12, 13, 17):
            field = block[{12: "bullet", 13: "ordered", 17: "todo"}[kind]]
            marker = f"{number}. " if kind == 13 else "- "
            text = text_content(field)
            if kind == 17:
                done = (field.get("style") or {}).get("done")
                text = ("[x] " if done else "[ ] ") + text
            item = text + ("\n" + nested if nested else "")
            return marker + item.replace("\n", "\n" + " " * len(marker))
        if kind in (15, 34):
            quoted = text_content(block.get("quote") or {})
            value = "\n\n".join(filter(None, [quoted, nested]))
            return "> " + value.replace("\n", "\n> ")
        if 3 <= kind <= 11:
            level = kind - 2
            text = "#" * min(level, 6) + " " + text_content(block[f"heading{level}"])
        elif kind == 2:
            text = text_content(block["text"])
            # 普通段落开头的列表符号和井号应作为文本保留。
            text = re.sub(r"^(#{1,6}|[-+]|\d+[.)])(?=\s)", lambda m: m[0][:-1] + "\\" + m[0][-1],
                          text, flags=re.MULTILINE)
        else:
            # 单元格、分栏等容器透传子块，未知叶节点在导出结果中保留位置。
            text = "" if nested or kind == 32 else f"【未支持的飞书块 {kind}】"
        return "\n\n".join(filter(None, [text.replace("\n", "  \n"), nested]))

    def _table(self, table: dict, children: list[str]) -> str:
        cells = table.get("cells") or children
        columns = table["property"]["column_size"]
        if not cells or columns < 1 or len(cells) % columns:
            raise FeiShuRequestException("文档表格的单元格数量与列数不匹配")
        rows = []
        for start in range(0, len(cells), columns):
            values = []
            for key in cells[start:start + columns]:
                value = self._siblings([key]).strip()
                values.append(re.sub(r" *\n", "<br>", value.replace("|", r"\|")))
            rows.append("| " + " | ".join(values) + " |")
        rows.insert(1, "| " + " | ".join(["---"] * columns) + " |")
        return "\n".join(rows)
