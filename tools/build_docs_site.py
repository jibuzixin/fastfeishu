#!/usr/bin/env python
"""构建 fastfeishu 文档站点（GitHub Pages）。

用法：
    python tools/build_docs_site.py            # 输出到 ./site
    python tools/build_docs_site.py --out dist # 指定输出目录

产物为纯静态 HTML（左侧导航 + 右侧正文），无需 Node / 主题框架，
直接把 site/ 目录配置为 GitHub Pages 的发布来源即可。
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import os
from pathlib import Path
from typing import Dict, List, Tuple

from markdown_it import MarkdownIt
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name, guess_lexer
from pygments import highlight
from pygments.util import ClassNotFound

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ASSETS = ROOT / "assets"

SITE_TITLE = "fastfeishu 文档"
SITE_TAGLINE = "用 Python 管理飞书云空间、文档、电子表格和机器人消息"
REPO_URL = "https://github.com/jibuzixin/fastfeishu"

# (分组标题, [(页面标题, markdown 源路径)]) —— 源路径相对仓库根目录
NAV = [
    ("开始", [
        ("项目首页", "README.md"),
        ("快速上手", "docs/getting-started.md"),
        ("项目架构", "docs/ARCHITECTURE.md"),
    ]),
    ("使用指南", [
        ("基础操作总览", "docs/basic-operations.md"),
        ("新版文档", "docs/docx.md"),
        ("云空间与文件夹", "docs/drive.md"),
        ("读取数据", "docs/reading.md"),
        ("写入数据", "docs/writing.md"),
        ("删除数据", "docs/deleting.md"),
        ("行列追加", "docs/rows-and-columns.md"),
        ("合并 / 查找 / 替换", "docs/cell-operations.md"),
        ("样式设置", "docs/styling.md"),
        ("高级操作", "docs/advanced.md"),
        ("单元格类型", "docs/cell-types.md"),
        ("批量处理工具", "docs/batch-utils.md"),
        ("Sheet 管理", "docs/sheet-management.md"),
        ("消息发送", "docs/message.md"),
        ("API 参考与异常", "docs/api-reference.md"),
        ("文档导出", "docs/EXPORT_GUIDE.md"),
    ]),
    ("参与开发", [
        ("贡献指南", "docs/CONTRIBUTING.md"),
        ("测试指南", "docs/TESTING.md"),
        ("集成测试指南", "docs/INTEGRATION_TESTS.md"),
    ]),
]

PAGES = [(title, src) for _, items in NAV for title, src in items]


# --------------------------------------------------------------------------- #
# Markdown 渲染
# --------------------------------------------------------------------------- #
LIGHT_STYLE = HtmlFormatter(nowrap=True, cssclass="hljs").get_style_defs(".hljs")
DARK_STYLE = HtmlFormatter(nowrap=True, style="monokai").get_style_defs(".hljs")


def highlight_css() -> str:
    """亮色用默认配色，暗色模式切换为 monokai，保证代码块对比度。"""
    return (
        LIGHT_STYLE
        + "\n@media (prefers-color-scheme: dark) {\n"
        + "\n".join("  " + line for line in DARK_STYLE.strip().splitlines())
        + "\n}\n"
    )


def build_highlighter() -> tuple[HtmlFormatter, MarkdownIt]:
    formatter = HtmlFormatter(nowrap=True, cssclass="hljs")
    md = (
        MarkdownIt("commonmark", {"html": True, "linkify": True, "typographer": False})
        .enable("table")
        .enable("strikethrough")
    )

    def fence(self, tokens, idx, options, env=None):  # noqa: ARG001
        """用 Pygments 高亮代码块，失败时回退为纯文本 <pre>。"""
        token = tokens[idx]
        info = (token.info or "").strip().split()
        lang = info[0] if info else ""
        code = token.content
        lexer = None
        for candidate in (lang, ""):
            try:
                lexer = get_lexer_by_name(candidate) if candidate else guess_lexer(code)
                break
            except ClassNotFound:
                continue
        if lexer is None:
            return False
        return f'<pre><code class="hljs">{highlight(code, lexer, formatter)}</code></pre>\n'

    md.add_render_rule("fence", fence)
    return formatter, md


# --------------------------------------------------------------------------- #
# 标题 / 锚点
# --------------------------------------------------------------------------- #

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def slugify(text: str) -> str:
    """生成锚点 id，规则与 GitHub 保持一致。

    小写 → 去掉标点（保留字母数字 / 下划线 / 连字符 / 中文）→ 空白转连字符。
    不裁剪首尾连字符：GitHub 对 ``🚀 30 秒快速开始`` 生成的是 ``-30-秒快速开始``。
    """
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s", "-", text)
    return text


class SlugCounter:
    """按出现顺序为标题生成唯一锚点（同名标题追加 ``-1``、``-2``）。"""

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def make(self, title: str) -> str:
        base = slugify(title)
        count = self._seen.get(base, 0)
        self._seen[base] = count + 1
        return base if count == 0 else f"{base}-{count}"


def headings_from_tokens(tokens) -> List[Tuple[int, str, str]]:
    """从 markdown-it 的 token 流中提取标题结构。

    返回 ``[(level, title, slug)]``。直接复用解析器的结果，代码块内的
    ``# 注释`` 不会被误当成标题 —— 这是手写围栏解析做不到的。

    slug 与正文注入的 id 来自同一次计算，保证侧边栏锚点与正文完全一致。
    """
    counter = SlugCounter()
    out: List[Tuple[int, str, str]] = []
    for i, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        level = int(token.tag[1:])
        title = ""
        if i + 1 < len(tokens) and tokens[i + 1].type == "inline":
            title = tokens[i + 1].content.strip()
        out.append((level, title, counter.make(title)))
    return out


def inject_heading_ids(tokens, headings: List[Tuple[int, str, str]]) -> None:
    """给 markdown-it 的标题 token 注入 id 属性。

    直接改 token 的 attr，渲染出的 ``<h2 id="...">`` 即可被锚点链接命中。
    """
    idx = 0
    for token in tokens:
        if token.type != "heading_open":
            continue
        if idx >= len(headings):
            break
        token.attrSet("id", headings[idx][2])
        idx += 1


def rewrite_links(md_text: str, source: Path) -> str:
    """把仓库相对链接改写为站点内部链接。"""
    def repl(match: re.Match) -> str:
        label, target = match.group(1), match.group(2)
        if target.startswith(("http://", "https://", "#", "mailto:")):
            return match.group(0)
        clean = target.split("#", 1)[0]
        anchor = target[len(clean):]
        if not clean:
            return match.group(0)
        resolved = (source.parent / clean).resolve()
        if resolved.suffix == ".md" and resolved.is_file():
            try:
                rel = Path(resolved).relative_to(ROOT).with_suffix(".html")
            except ValueError:
                return match.group(0)
            href = os.path.relpath(rel, source.parent)
            return f"[{label}]({Path(href).as_posix()}{anchor})"
        if not resolved.exists():
            try:
                resolved.relative_to(ROOT)
            except ValueError:
                return match.group(0)  # 指向仓库外（如 ../../actions），原样保留
            return f"{label}（链接失效：{target}）"
        return match.group(0)

    return re.sub(r"\[([^\]]*)\]\(([^)\s]+)\)", repl, md_text)


# --------------------------------------------------------------------------- #
# 页面模板
# --------------------------------------------------------------------------- #
def render_nav(current: str, toc_map: Dict[str, List[Tuple[int, str, str]]]) -> str:
    """渲染左侧导航。

    只有**当前页**在页面链接下方展开该页的小节，其余页面只显示页面链接 ——
    避免每个页面都挂一个「本页小节」折叠块，侧边栏噪音太大。
    """
    current_dir = Path(current).parent
    parts = ['<nav class="sidebar">']
    for group, items in NAV:
        parts.append('<div class="nav-group">')
        parts.append(f'<div class="nav-group-title">{html.escape(group)}</div>')
        for title, src in items:
            href = os.path.relpath(Path(src).with_suffix(".html"), current_dir)
            active = " active" if src == current else ""
            parts.append(
                f'<a class="nav-item{active}" href="{href}">{html.escape(title)}</a>'
            )
            if not active:
                continue
            headings = [h for h in toc_map.get(src, []) if h[0] <= 3]
            if not headings:
                continue
            parts.append('<div class="nav-sub">')
            for level, h_title, slug in headings:
                cls = "nav-subitem nav-subitem-3" if level == 3 else "nav-subitem"
                parts.append(
                    f'<a class="{cls}" href="#{slug}">{html.escape(h_title)}</a>'
                )
            parts.append("</div>")
        parts.append("</div>")
    parts.append(
        f'<a class="nav-repo" href="{REPO_URL}" target="_blank" rel="noopener">GitHub 仓库 ↗</a>'
    )
    parts.append("</nav>")
    return "\n".join(parts)


def render_page(title: str, source: str, body: str, toc_map, prev_page=None, next_page=None) -> str:
    nav = render_nav(source, toc_map)
    depth = len(Path(source).parent.parts)  # README.md 在根目录 → 0
    prefix = "../" * depth
    heading = title

    pager = []
    if prev_page:
        p_title, p_src = prev_page
        p_href = os.path.relpath(Path(p_src).with_suffix(".html"), Path(source).parent)
        pager.append(
            f'<a class="pager-link pager-prev" href="{p_href}">'
            f'<span class="pager-dir">← 上一页</span>'
            f'<span class="pager-title">{html.escape(p_title)}</span></a>'
        )
    if next_page:
        n_title, n_src = next_page
        n_href = os.path.relpath(Path(n_src).with_suffix(".html"), Path(source).parent)
        pager.append(
            f'<a class="pager-link pager-next" href="{n_href}">'
            f'<span class="pager-dir">下一页 →</span>'
            f'<span class="pager-title">{html.escape(n_title)}</span></a>'
        )
    pager_html = f'<nav class="pager">{"".join(pager)}</nav>' if pager else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · {SITE_TITLE}</title>
<meta name="description" content="{html.escape(SITE_TAGLINE)}">
<link rel="icon" href="{prefix}assets/logo.svg">
<link rel="stylesheet" href="{prefix}assets/pygments.css">
<link rel="stylesheet" href="{prefix}assets/style.css">
</head>
<body>
<a class="skip-link" href="#content">跳到正文</a>
<div class="progress" id="progress"></div>
<header class="topbar">
  <a class="brand" href="{prefix}index.html">
    <img src="{prefix}assets/logo.svg" alt="" width="26" height="26">
    <span>fastfeishu</span>
  </a>
  <span class="topbar-doc">{html.escape(heading)}</span>
</header>
<div class="layout">
{nav}
<main class="content" id="content">
{body}
{pager_html}
<p class="footer">由 <code>tools/build_docs_site.py</code> 从 Markdown 生成 · 文档以仓库 <code>docs/</code> 为准</p>
</main>
</div>
<script>
(function () {{
  // 站内锚点平滑滚动
  document.querySelectorAll('.content a[href^="#"]').forEach(function (a) {{
    a.addEventListener('click', function (e) {{
      var id = decodeURIComponent(a.getAttribute('href').slice(1));
      var el = id && document.getElementById(id);
      if (!el) return;
      e.preventDefault();
      history.replaceState(null, '', '#' + id);
      el.scrollIntoView({{behavior: 'smooth', block: 'start'}});
    }});
  }});

  // 阅读进度条
  var bar = document.getElementById('progress');
  function updateProgress() {{
    var doc = document.documentElement;
    var max = doc.scrollHeight - doc.clientHeight;
    var ratio = max > 0 ? (doc.scrollTop / max) : 0;
    bar.style.width = Math.min(100, Math.max(0, ratio * 100)) + '%';
  }}
  document.addEventListener('scroll', updateProgress, {{passive: true}});
  updateProgress();

  // 代码块复制按钮
  document.querySelectorAll('.content pre').forEach(function (pre) {{
    var code = pre.querySelector('code');
    if (!code) return;
    var btn = document.createElement('button');
    btn.className = 'copy-btn';
    btn.type = 'button';
    btn.textContent = '复制';
    btn.addEventListener('click', function () {{
      navigator.clipboard.writeText(code.innerText).then(function () {{
        btn.textContent = '已复制';
        setTimeout(function () {{ btn.textContent = '复制'; }}, 1600);
      }});
    }});
    pre.appendChild(btn);
  }});

  // 标题悬停显示锚点
  document.querySelectorAll('.content h2[id], .content h3[id]').forEach(function (h) {{
    var a = document.createElement('a');
    a.className = 'anchor-link';
    a.href = '#' + h.id;
    a.textContent = '#';
    a.setAttribute('aria-label', '本节链接');
    h.appendChild(a);
  }});
}})();
</script>
</body>
</html>
"""


CSS = """/* fastfeishu docs site */
:root {
  --bg: #ffffff;
  --bg-soft: #f6f8fa;
  --bg-code: #f6f8fa;
  --bg-hover: #eef1f5;
  --border: #e4e8ee;
  --border-soft: #eef1f5;
  --text: #1f2328;
  --text-soft: #5b6572;
  --text-faint: #8b949e;
  --accent: #2f6feb;
  --accent-soft: #eaf1ff;
  --accent-border: #c7dbff;
  --code-text: #1f2328;
  --sidebar-w: 272px;
  --topbar-h: 58px;
  --content-w: 860px;
  --radius: 12px;
  --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  --shadow-sm: 0 1px 2px rgba(31, 35, 40, .04);
  --shadow-md: 0 4px 16px rgba(31, 35, 40, .06);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0d1117;
    --bg-soft: #161b22;
    --bg-code: #151b23;
    --bg-hover: #1c232c;
    --border: #2b3440;
    --border-soft: #21262d;
    --text: #e6edf3;
    --text-soft: #9198a1;
    --text-faint: #6e7681;
    --accent: #6ea8ff;
    --accent-soft: #16243d;
    --accent-border: #23406b;
    --code-text: #e6edf3;
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, .3);
    --shadow-md: 0 4px 16px rgba(0, 0, 0, .35);
  }
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; scroll-padding-top: calc(var(--topbar-h) + 12px); }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 15.5px;
  line-height: 1.8;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 4px; }
.skip-link { position: absolute; left: -9999px; }
.skip-link:focus { left: 8px; top: 8px; background: var(--bg); padding: 8px; z-index: 20; }

/* 阅读进度条 */
.progress {
  position: fixed; top: 0; left: 0; height: 2px; width: 0;
  background: linear-gradient(90deg, var(--accent), #7c5cff);
  z-index: 30; transition: width .1s linear;
}

/* top bar */
.topbar {
  position: sticky; top: 0; z-index: 5;
  height: var(--topbar-h);
  display: flex; align-items: center; gap: 14px;
  padding: 0 24px;
  background: color-mix(in srgb, var(--bg) 82%, transparent);
  backdrop-filter: saturate(180%) blur(12px);
  border-bottom: 1px solid var(--border-soft);
}
.brand {
  display: flex; align-items: center; gap: 9px;
  font-weight: 700; color: var(--text); font-size: 15.5px; letter-spacing: -.01em;
}
.brand:hover { text-decoration: none; }
.brand img { border-radius: 7px; }
.topbar-doc {
  color: var(--text-faint); font-size: 13px;
  padding-left: 14px; border-left: 1px solid var(--border);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* layout */
.layout { display: flex; align-items: flex-start; }
.sidebar {
  position: sticky; top: var(--topbar-h);
  width: var(--sidebar-w); flex: 0 0 var(--sidebar-w);
  height: calc(100vh - var(--topbar-h));
  overflow-y: auto;
  padding: 26px 16px 48px 22px;
  border-right: 1px solid var(--border-soft);
  scrollbar-width: thin;
}
.sidebar::-webkit-scrollbar { width: 8px; }
.sidebar::-webkit-scrollbar-thumb {
  background: var(--border); border-radius: 4px; border: 2px solid var(--bg);
}
.nav-group { margin-bottom: 22px; }
.nav-group-title {
  font-size: 11px; font-weight: 700; letter-spacing: .09em;
  text-transform: uppercase; color: var(--text-faint);
  margin: 0 0 8px 12px;
}
.nav-item {
  display: block; padding: 6px 12px; border-radius: 8px;
  color: var(--text-soft); font-size: 14px; line-height: 1.55;
  transition: background .12s ease, color .12s ease;
}
.nav-item:hover { background: var(--bg-hover); color: var(--text); text-decoration: none; }
.nav-item.active {
  background: var(--accent-soft); color: var(--accent);
  font-weight: 600; box-shadow: inset 2px 0 0 var(--accent);
}

/* 当前页的小节 */
.nav-sub {
  margin: 4px 0 8px 14px; padding: 2px 0 2px 12px;
  border-left: 1px solid var(--border);
}
.nav-subitem {
  display: block; padding: 3px 8px; border-radius: 6px;
  color: var(--text-faint); font-size: 13px; line-height: 1.55;
  transition: color .12s ease, background .12s ease;
}
.nav-subitem:hover {
  color: var(--accent); background: var(--bg-hover); text-decoration: none;
}
.nav-subitem-3 { padding-left: 20px; font-size: 12.5px; }
.nav-repo {
  display: block; margin: 26px 12px 0; padding-top: 16px;
  border-top: 1px solid var(--border-soft); font-size: 13.5px; color: var(--text-soft);
}

/* content —— 在右侧区域内居中 */
.content {
  flex: 1 1 auto; min-width: 0;
  max-width: var(--content-w);
  margin: 0 auto;
  padding: 44px 40px 88px;
}
.content > h1:first-child { margin-top: 0; }
h1 {
  font-size: 32px; line-height: 1.28; margin: 0 0 26px;
  letter-spacing: -.02em; font-weight: 700;
}
h1 + p, h1 + ul, h1 + ol { margin-top: 0; }
h2 {
  font-size: 21px; font-weight: 650; margin: 46px 0 14px;
  padding-top: 18px; letter-spacing: -.012em;
  border-top: 1px solid var(--border-soft);
}
h3 {
  font-size: 17px; font-weight: 650; margin: 30px 0 10px; letter-spacing: -.008em;
}
h4 { font-size: 15.5px; font-weight: 650; margin: 24px 0 8px; color: var(--text); }
p { margin: 12px 0; }
ul, ol { padding-left: 24px; }
li { margin: 6px 0; }
li > ul, li > ol { margin: 4px 0; }
blockquote {
  margin: 18px 0; padding: 12px 18px;
  border-left: 3px solid var(--accent-border);
  background: var(--bg-soft); border-radius: 0 10px 10px 0;
  color: var(--text-soft);
}
blockquote > :first-child { margin-top: 0; }
blockquote > :last-child { margin-bottom: 0; }
hr { border: 0; border-top: 1px solid var(--border-soft); margin: 34px 0; }
code {
  font-family: var(--mono); font-size: .86em;
  background: var(--bg-code); padding: .18em .42em;
  border-radius: 6px; border: 1px solid var(--border-soft);
  word-break: break-word;
}
pre {
  position: relative;
  background: var(--bg-code); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 16px 18px;
  overflow-x: auto; line-height: 1.65;
  box-shadow: var(--shadow-sm);
}
pre code, pre code.hljs {
  background: transparent; padding: 0; border: 0; font-size: 13px;
}
.copy-btn {
  position: absolute; top: 10px; right: 10px;
  padding: 3px 9px; font-size: 11.5px; font-family: var(--sans);
  color: var(--text-soft); background: var(--bg);
  border: 1px solid var(--border); border-radius: 6px;
  cursor: pointer; opacity: 0; transition: opacity .15s ease, color .15s ease;
}
pre:hover .copy-btn { opacity: 1; }
.copy-btn:hover { color: var(--accent); border-color: var(--accent-border); }
table {
  border-collapse: collapse; width: 100%; margin: 18px 0; font-size: 13.5px;
  display: block; overflow-x: auto; border-radius: 10px;
}
th, td { border: 1px solid var(--border); padding: 9px 13px; text-align: left; }
th { background: var(--bg-soft); font-weight: 650; white-space: nowrap; }
tbody tr:nth-child(even) { background: color-mix(in srgb, var(--bg-soft) 45%, transparent); }
tbody tr:hover { background: var(--accent-soft); }
img { max-width: 100%; border-radius: 8px; }

/* 标题锚点 */
.anchor-link {
  margin-left: 8px; color: var(--text-faint);
  opacity: 0; font-weight: 400; text-decoration: none;
  transition: opacity .12s ease;
}
h2:hover .anchor-link, h3:hover .anchor-link { opacity: 1; }
.anchor-link:hover { color: var(--accent); text-decoration: none; }

/* 上下页导航 */
.pager {
  display: flex; gap: 14px; margin-top: 56px;
  border-top: 1px solid var(--border-soft); padding-top: 24px;
}
.pager-link {
  flex: 1 1 0; padding: 12px 16px; border-radius: 10px;
  border: 1px solid var(--border); background: var(--bg);
  transition: border-color .12s ease, background .12s ease;
}
.pager-link:hover { border-color: var(--accent-border); background: var(--bg-soft); text-decoration: none; }
.pager-next { text-align: right; }
.pager-dir { display: block; font-size: 12px; color: var(--text-faint); }
.pager-title { display: block; color: var(--text); font-weight: 600; margin-top: 2px; }
.pager-link:hover .pager-title { color: var(--accent); }

.footer { color: var(--text-faint); font-size: 12.5px; margin-top: 32px; }

@media (max-width: 900px) {
  .layout { display: block; }
  .sidebar {
    position: static; width: auto; height: auto;
    border-right: 0; border-bottom: 1px solid var(--border-soft);
    padding: 18px 22px;
  }
  .content { padding: 28px 22px 64px; max-width: 100%; }
  .topbar-doc { display: none; }
  .pager { flex-direction: column; }
}
"""


def build(out_dir: Path) -> None:
    formatter, md = build_highlighter()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "assets").mkdir(parents=True)

    (out_dir / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (out_dir / "assets" / "pygments.css").write_text(highlight_css(), encoding="utf-8")
    for svg in ASSETS.glob("*.svg"):
        shutil.copy2(svg, out_dir / "assets" / svg.name)
    if (ROOT / "LICENSE").is_file():      # README 中的许可证链接
        shutil.copy2(ROOT / "LICENSE", out_dir / "LICENSE")

    missing = []
    # 先解析全部页面，收集标题结构（供侧边栏渲染小节导航）
    parsed: Dict[str, tuple] = {}
    toc_map: Dict[str, List[Tuple[int, str, str]]] = {}
    for _, src in PAGES:
        source = ROOT / src
        if not source.is_file():
            continue
        text = rewrite_links(source.read_text(encoding="utf-8"), source)
        tokens = md.parse(text)
        headings = headings_from_tokens(tokens)
        parsed[src] = (tokens, headings)
        toc_map[src] = headings

    for index, (title, src) in enumerate(PAGES):
        source = ROOT / src
        if not source.is_file():
            missing.append(src)
            continue
        tokens, headings = parsed[src]
        inject_heading_ids(tokens, headings)
        html_out = md.renderer.render(tokens, md.options, {})
        target = out_dir / Path(src).with_suffix(".html")
        target.parent.mkdir(parents=True, exist_ok=True)
        prev_page = PAGES[index - 1] if index > 0 else None
        next_page = PAGES[index + 1] if index + 1 < len(PAGES) else None
        target.write_text(
            render_page(title, src, html_out, toc_map, prev_page, next_page),
            encoding="utf-8",
        )

    index = out_dir / "index.html"
    readme_page = out_dir / "README.html"
    if readme_page.is_file():
        index.write_text(
            readme_page.read_text(encoding="utf-8").replace('href="README.html"', 'href="index.html"'),
            encoding="utf-8",
        )

    if missing:
        print("⚠️  缺失文档：", ", ".join(missing))
    print(f"✅ 已生成 {len(PAGES) - len(missing)} 个页面 → {out_dir}")
    print(f"   本地预览：python -m http.server -d {out_dir} 8000")


def main() -> None:
    parser = argparse.ArgumentParser(description="构建 fastfeishu 文档站点")
    parser.add_argument("--out", default="site", help="输出目录（默认 site/）")
    args = parser.parse_args()
    build((ROOT / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out))


if __name__ == "__main__":
    main()
