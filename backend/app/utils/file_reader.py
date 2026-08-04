"""
文件读取工具：从上传的文件中提取文本内容，供 AI 理解。

支持：
  图片  → base64（传给 MiniMax vision 或 DashScope OCR）
  PDF   → PyMuPDF 文字提取
  DOCX  → python-docx 段落提取
  XLSX  → openpyxl 表格转 Markdown
  PPTX  → python-pptx 文本提取
  TXT/MD/CSV/JSON → 直接读取
  其他二进制 → 拒绝，返回错误提示
"""

from __future__ import annotations

import base64
import io
import logging
import os
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger(__name__)

# 文件类型上限
MAX_IMAGE_BYTES = 10 * 1024 * 1024   # 10 MB
MAX_DOC_BYTES   = 30 * 1024 * 1024   # 30 MB
MAX_TEXT_CHARS  = 50_000             # 纯文本截断上限（约 50KB）

# 已知二进制扩展（拒绝提取文本）
_BINARY_EXTS = frozenset({
    ".zip", ".tar", ".gz", ".bz2", ".7z", ".rar", ".xz",
    ".exe", ".dll", ".so", ".dylib",
    ".mp3", ".mp4", ".mov", ".avi", ".mkv", ".flv", ".webm",
    ".ogg", ".wav", ".aac", ".flac",
    ".pyc", ".class", ".jar", ".wasm",
    ".ico", ".bmp", ".tiff", ".tif",
})

# 图片扩展
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})

# 纯文本扩展
_TEXT_EXTS = frozenset({
    ".txt", ".md", ".markdown", ".csv", ".json", ".yaml", ".yml",
    ".xml", ".html", ".htm", ".log", ".ini", ".toml", ".cfg",
    ".py", ".js", ".ts", ".go", ".java", ".rs", ".c", ".cpp", ".h",
    ".sh", ".bat", ".sql",
})


# ---------------------------------------------------------------------------
# 对外主入口
# ---------------------------------------------------------------------------

def extract_file_content(file_bytes: bytes, filename: str) -> Dict[str, Any]:
    """
    从文件字节流中提取可供 AI 使用的内容。

    返回 dict：
      {
        "type": "image" | "text" | "error",
        "content": str,          # type=text 时为提取的文本
        "base64": str,           # type=image 时为 base64 编码
        "mime_type": str,        # type=image 时的 MIME 类型
        "filename": str,
        "size_bytes": int,
        "truncated": bool,       # 文本是否被截断
      }
    """
    ext = Path(filename).suffix.lower()
    size = len(file_bytes)

    # ── 二进制黑名单 ──────────────────────────────────────────────
    if ext in _BINARY_EXTS:
        return _error(filename, f"不支持的文件类型 {ext}，无法提取内容。")

    # ── 图片 ──────────────────────────────────────────────────────
    if ext in _IMAGE_EXTS:
        if size > MAX_IMAGE_BYTES:
            return _error(filename, f"图片超过 {MAX_IMAGE_BYTES // 1024 // 1024}MB 限制。")
        return _image_result(filename, file_bytes, ext)

    # ── PDF ───────────────────────────────────────────────────────
    if ext == ".pdf":
        if size > MAX_DOC_BYTES:
            return _error(filename, f"PDF 超过 {MAX_DOC_BYTES // 1024 // 1024}MB 限制。")
        return _read_pdf(filename, file_bytes)

    # ── Word ──────────────────────────────────────────────────────
    if ext in (".docx",):
        if size > MAX_DOC_BYTES:
            return _error(filename, f"Word 文档超过限制。")
        return _read_docx(filename, file_bytes)

    # ── Excel ─────────────────────────────────────────────────────
    if ext in (".xlsx", ".xls"):
        if size > MAX_DOC_BYTES:
            return _error(filename, f"Excel 文件超过限制。")
        return _read_xlsx(filename, file_bytes)

    # ── PowerPoint ───────────────────────────────────────────────
    if ext in (".pptx",):
        if size > MAX_DOC_BYTES:
            return _error(filename, f"PPT 文件超过限制。")
        return _read_pptx(filename, file_bytes)

    # ── 纯文本 ───────────────────────────────────────────────────
    if ext in _TEXT_EXTS:
        return _read_text(filename, file_bytes)

    # ── 未知类型：尝试作为文本 ────────────────────────────────────
    try:
        return _read_text(filename, file_bytes)
    except Exception:
        return _error(filename, f"无法识别的文件类型 {ext}。")


def build_vision_message(file_info: Dict[str, Any], user_text: str) -> list:
    """
    将图片文件信息 + 用户问题组合为 MiniMax vision 格式的 messages。
    仅在 type=image 时有意义。
    """
    if file_info["type"] != "image":
        raise ValueError("build_vision_message 只接受 type=image 的文件信息")

    return [
        {
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:{file_info['mime_type']};base64,{file_info['base64']}"
                    },
                },
                {"type": "text", "text": user_text or "请描述图片内容。"},
            ],
        }
    ]


# ---------------------------------------------------------------------------
# 内部实现
# ---------------------------------------------------------------------------

def _image_result(filename: str, data: bytes, ext: str) -> Dict[str, Any]:
    mime_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    mime = mime_map.get(ext, "image/jpeg")
    b64 = base64.b64encode(data).decode()
    return {
        "type": "image",
        "content": f"[图片文件: {filename}]",
        "base64": b64,
        "mime_type": mime,
        "filename": filename,
        "size_bytes": len(data),
        "truncated": False,
    }


def _read_pdf(filename: str, data: bytes) -> Dict[str, Any]:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return _error(filename, "PDF 解析需要安装 PyMuPDF：uv pip install pymupdf")

    try:
        doc = fitz.open(stream=data, filetype="pdf")
        parts = []
        for i, page in enumerate(doc):
            text = page.get_text("text").strip()
            if text:
                parts.append(f"--- 第{i+1}页 ---\n{text}")
        doc.close()

        full_text = "\n\n".join(parts)
        return _text_result(filename, full_text, len(data))
    except Exception as e:
        return _error(filename, f"PDF 解析失败: {e}")


def _read_docx(filename: str, data: bytes) -> Dict[str, Any]:
    try:
        from docx import Document
    except ImportError:
        return _error(filename, "Word 解析需要安装 python-docx：uv pip install python-docx")

    try:
        doc = Document(io.BytesIO(data))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

        # 提取表格内容
        for table in doc.tables:
            rows = []
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                rows.append(" | ".join(cells))
            if rows:
                paragraphs.append("\n".join(rows))

        full_text = "\n\n".join(paragraphs)
        return _text_result(filename, full_text, len(data))
    except Exception as e:
        return _error(filename, f"Word 解析失败: {e}")


def _read_xlsx(filename: str, data: bytes) -> Dict[str, Any]:
    try:
        import openpyxl
    except ImportError:
        return _error(filename, "Excel 解析需要安装 openpyxl：uv pip install openpyxl")

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        parts = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                if any(c.strip() for c in cells):
                    rows.append(" | ".join(cells))
            if rows:
                parts.append(f"## 工作表: {sheet_name}\n" + "\n".join(rows))
        wb.close()

        full_text = "\n\n".join(parts)
        return _text_result(filename, full_text, len(data))
    except Exception as e:
        return _error(filename, f"Excel 解析失败: {e}")


def _read_pptx(filename: str, data: bytes) -> Dict[str, Any]:
    try:
        from pptx import Presentation
    except ImportError:
        return _error(filename, "PPT 解析需要安装 python-pptx：uv pip install python-pptx")

    try:
        prs = Presentation(io.BytesIO(data))
        parts = []
        for i, slide in enumerate(prs.slides):
            texts = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    texts.append(shape.text.strip())
            if texts:
                parts.append(f"--- 第{i+1}张幻灯片 ---\n" + "\n".join(texts))

        full_text = "\n\n".join(parts)
        return _text_result(filename, full_text, len(data))
    except Exception as e:
        return _error(filename, f"PPT 解析失败: {e}")


def _read_text(filename: str, data: bytes) -> Dict[str, Any]:
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            text = data.decode(encoding)
            return _text_result(filename, text, len(data))
        except UnicodeDecodeError:
            continue
    return _error(filename, "文件编码无法识别，无法作为文本读取。")


def _text_result(filename: str, text: str, size_bytes: int) -> Dict[str, Any]:
    truncated = False
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n…（内容过长，已截断）"
        truncated = True
    return {
        "type": "text",
        "content": text,
        "base64": "",
        "mime_type": "text/plain",
        "filename": filename,
        "size_bytes": size_bytes,
        "truncated": truncated,
    }


def _error(filename: str, message: str) -> Dict[str, Any]:
    return {
        "type": "error",
        "content": message,
        "base64": "",
        "mime_type": "",
        "filename": filename,
        "size_bytes": 0,
        "truncated": False,
    }
