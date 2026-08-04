"""
文件生成工具：根据 AI 指令生成文件并保存到临时目录。

AI 在回复中嵌入特殊标记请求生成文件：
  [[GEN_FILE:xlsx:filename.xlsx:内容描述]]
  [[GEN_FILE:docx:filename.docx:内容描述]]
  [[GEN_FILE:txt:filename.txt:内容描述]]

generate_files_from_response() 扫描 AI 回复文本，提取所有 [[GEN_FILE:...]] 标记，
调用对应生成器写入 /tmp/wenxin_files/，并返回 (清理后的文本, [文件路径列表])。

之后各渠道（飞书、企业微信）调用自己的文件发送接口，把文件发给用户。
"""

from __future__ import annotations

import io
import logging
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# AI 回复中文件生成标记的正则
# 格式: [[GEN_FILE:类型:文件名:JSON内容或描述]]
_GEN_FILE_PATTERN = re.compile(
    r'\[\[GEN_FILE:(?P<ftype>[a-z]+):(?P<fname>[^\]|:]+):(?P<body>[^\]]+)\]\]',
    re.DOTALL
)

# 临时文件目录（进程生命周期内复用）
_TMP_DIR = Path(tempfile.gettempdir()) / "wenxin_files"
_TMP_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------------------------
# 对外主入口
# ---------------------------------------------------------------------------

def generate_files_from_response(text: str) -> Tuple[str, List[str]]:
    """
    扫描 AI 回复文本，提取 [[GEN_FILE:...]] 标记，生成文件。

    返回：(清理标记后的文本, 生成文件的本地路径列表)
    """
    matches = list(_GEN_FILE_PATTERN.finditer(text))
    if not matches:
        return text, []

    file_paths: List[str] = []

    for m in matches:
        ftype = m.group("ftype").lower().strip()
        fname = m.group("fname").strip()
        body  = m.group("body").strip()

        try:
            path = _dispatch(ftype, fname, body)
            if path:
                file_paths.append(path)
                logger.info("[FileGen] 生成文件: %s", path)
        except Exception as e:
            logger.error("[FileGen] 生成文件失败 (%s / %s): %s", ftype, fname, e)

    # 清除标记
    cleaned = _GEN_FILE_PATTERN.sub("", text).strip()
    # 收缩多余空行
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    return cleaned, file_paths


def generate_excel(
    filename: str,
    sheets: Dict[str, List[List]],
) -> str:
    """
    直接生成 Excel 文件（供路由层直接调用）。

    sheets: {"Sheet1": [[header1, header2, ...], [row1col1, ...], ...]}
    返回本地文件路径。
    """
    try:
        import openpyxl
    except ImportError:
        raise RuntimeError("生成 Excel 需要 openpyxl：uv pip install openpyxl")

    path = _unique_path(filename, "xlsx")
    wb = openpyxl.Workbook()
    first = True
    for sheet_name, rows in sheets.items():
        if first:
            ws = wb.active
            ws.title = sheet_name
            first = False
        else:
            ws = wb.create_sheet(sheet_name)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return str(path)


def generate_word(filename: str, paragraphs: List[str], title: str = "") -> str:
    """
    直接生成 Word 文件（供路由层直接调用）。

    paragraphs: 段落字符串列表。
    返回本地文件路径。
    """
    try:
        from docx import Document
        from docx.shared import Pt
    except ImportError:
        raise RuntimeError("生成 Word 需要 python-docx：uv pip install python-docx")

    path = _unique_path(filename, "docx")
    doc = Document()
    if title:
        doc.add_heading(title, level=1)
    for para in paragraphs:
        doc.add_paragraph(para)
    doc.save(path)
    return str(path)


def generate_text(filename: str, content: str) -> str:
    """生成纯文本文件，返回本地路径。"""
    path = _unique_path(filename, "txt")
    path.write_text(content, encoding="utf-8")
    return str(path)


def generate_csv(filename: str, rows: List[List]) -> str:
    """生成 CSV 文件，返回本地路径。"""
    import csv
    path = _unique_path(filename, "csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerows(rows)
    return str(path)


# ---------------------------------------------------------------------------
# 内部：标记分发器
# ---------------------------------------------------------------------------

def _dispatch(ftype: str, fname: str, body: str) -> Optional[str]:
    """根据文件类型调用对应生成器。body 为 JSON 字符串或纯文本描述。"""
    import json as _json

    # 尝试把 body 解析为 JSON 结构数据
    data = None
    try:
        data = _json.loads(body)
    except Exception:
        pass  # 纯文本描述，交给各生成器处理

    if ftype in ("xlsx", "xls", "excel"):
        return _gen_excel(fname, body, data)
    elif ftype in ("docx", "word", "doc"):
        return _gen_docx(fname, body, data)
    elif ftype in ("txt", "text", "md", "markdown"):
        return _gen_txt(fname, body, data)
    elif ftype in ("csv",):
        return _gen_csv(fname, body, data)
    else:
        logger.warning("[FileGen] 未知文件类型: %s，尝试作为文本处理", ftype)
        return _gen_txt(fname, body, data)


def _gen_excel(fname: str, body: str, data) -> str:
    """
    从 JSON 结构或纯文本生成 Excel。

    data 期望格式（任一）：
      {"sheets": {"Sheet1": [[...], [...]]}}
      {"headers": [...], "rows": [[...], ...]}
      [[...], [...]]   ← 直接是二维数组（单 sheet）
    """
    try:
        import openpyxl
    except ImportError:
        raise RuntimeError("需要 openpyxl")

    path = _unique_path(fname, "xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active

    if isinstance(data, dict) and "sheets" in data:
        first = True
        for sheet_name, rows in data["sheets"].items():
            if first:
                ws.title = sheet_name
                first = False
            else:
                ws = wb.create_sheet(sheet_name)
            for row in rows:
                ws.append([str(c) if c is not None else "" for c in row])
    elif isinstance(data, dict) and "rows" in data:
        if "headers" in data:
            ws.append(data["headers"])
        for row in data.get("rows", []):
            ws.append([str(c) if c is not None else "" for c in row])
    elif isinstance(data, list):
        for row in data:
            if isinstance(row, list):
                ws.append([str(c) if c is not None else "" for c in row])
    else:
        # 纯文本降级：每行一格
        for line in body.splitlines():
            ws.append([line])

    wb.save(path)
    return str(path)


def _gen_docx(fname: str, body: str, data) -> str:
    """从 JSON 结构或纯文本生成 Word 文档。"""
    try:
        from docx import Document
    except ImportError:
        raise RuntimeError("需要 python-docx")

    path = _unique_path(fname, "docx")
    doc = Document()

    if isinstance(data, dict):
        title = data.get("title", "")
        if title:
            doc.add_heading(title, level=1)
        for para in data.get("paragraphs", []):
            doc.add_paragraph(str(para))
        # 支持表格
        table_data = data.get("table")
        if table_data and isinstance(table_data, list) and len(table_data) > 0:
            headers = table_data[0]
            t = doc.add_table(rows=1, cols=len(headers))
            t.style = "Table Grid"
            hdr = t.rows[0].cells
            for i, h in enumerate(headers):
                hdr[i].text = str(h)
            for row_data in table_data[1:]:
                row = t.add_row().cells
                for i, val in enumerate(row_data):
                    if i < len(row):
                        row[i].text = str(val) if val is not None else ""
    else:
        # 纯文本：按行写段落
        for line in body.splitlines():
            doc.add_paragraph(line)

    doc.save(path)
    return str(path)


def _gen_txt(fname: str, body: str, data) -> str:
    """生成纯文本/Markdown 文件。"""
    path = _unique_path(fname, Path(fname).suffix.lstrip(".") or "txt")
    content = body if data is None else (
        data if isinstance(data, str) else
        "\n".join(str(v) for v in data) if isinstance(data, list) else body
    )
    path.write_text(content, encoding="utf-8")
    return str(path)


def _gen_csv(fname: str, body: str, data) -> str:
    """生成 CSV 文件。"""
    import csv
    path = _unique_path(fname, "csv")
    rows: List[List] = []
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        if "headers" in data:
            rows.append(data["headers"])
        rows.extend(data.get("rows", []))
    else:
        for line in body.splitlines():
            rows.append([line])

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerows(rows)
    return str(path)


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _unique_path(filename: str, default_ext: str) -> Path:
    """在临时目录中生成不冲突的文件路径。"""
    stem = Path(filename).stem or "file"
    ext  = Path(filename).suffix.lstrip(".") or default_ext
    uid  = uuid.uuid4().hex[:8]
    return _TMP_DIR / f"{stem}_{uid}.{ext}"


def cleanup_old_files(max_age_seconds: int = 3600) -> int:
    """清理超过指定时间的临时文件，返回删除数量。"""
    import time
    now = time.time()
    deleted = 0
    for f in _TMP_DIR.iterdir():
        try:
            if now - f.stat().st_mtime > max_age_seconds:
                f.unlink()
                deleted += 1
        except Exception:
            pass
    return deleted
