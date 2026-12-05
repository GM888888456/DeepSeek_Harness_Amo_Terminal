# -*- coding: utf-8 -*-
"""本地资料导入器：只读本机文件、只写本地 AKC SQLite，不联网、不调用 LLM。"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from .enums import KnowledgeCategory, KnowledgeSourceType, KnowledgeStatus, VerificationLevel
from .models import KnowledgeEntry


MAX_FILE_BYTES = 50 * 1024 * 1024
CHUNK_CHARS = 520
CHUNK_OVERLAP = 70
SUPPORTED = {".txt", ".md", ".markdown", ".html", ".htm", ".pdf", ".docx", ".epub", ".csv", ".json", ".xml"}


@dataclass(frozen=True)
class Section:
    text: str
    title: str = ""
    page: int | None = None


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.headings = []
        self._heading = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip += 1
        elif tag in {"h1", "h2", "h3"}:
            self._heading = True
            self.parts.append("\n")
        elif tag in {"p", "div", "li", "section", "article", "br", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg"} and self._skip:
            self._skip -= 1
        elif tag in {"h1", "h2", "h3"}:
            self._heading = False
            self.parts.append("\n")
        elif tag in {"p", "div", "li", "section", "article", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        value = html.unescape(data)
        if value.strip():
            self.parts.append(value)
            if self._heading:
                self.headings.append(value.strip())


def _clean(text):
    text = str(text or "").replace("\x00", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _xml_text(raw, wanted):
    root = ElementTree.fromstring(raw)
    values = []
    for node in root.iter():
        local = node.tag.rsplit("}", 1)[-1].lower()
        if local in wanted and node.text and node.text.strip():
            values.append(node.text.strip())
    return "\n".join(values)


def _epub_sections(raw):
    sections = []
    with zipfile.ZipFile(raw) as archive:
        container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
        rootfile = next((node for node in container.iter()
                         if node.tag.rsplit("}", 1)[-1] == "rootfile"), None)
        if rootfile is None:
            raise ValueError("epub_package_not_found")
        opf_path = rootfile.attrib.get("full-path", "")
        opf = ElementTree.fromstring(archive.read(opf_path))
        manifest = {}
        spine = []
        for node in opf.iter():
            local = node.tag.rsplit("}", 1)[-1]
            if local == "item":
                manifest[node.attrib.get("id", "")] = node.attrib.get("href", "")
            elif local == "itemref":
                spine.append(node.attrib.get("idref", ""))
        base = PurePosixPath(opf_path).parent
        names = [str(base / manifest[key]) for key in spine if key in manifest]
        if not names:
            names = sorted(n for n in archive.namelist()
                           if n.lower().endswith((".xhtml", ".html", ".htm")))
        for name in names:
            parser = _HTMLText()
            parser.feed(archive.read(name).decode("utf-8", errors="replace"))
            text = _clean("".join(parser.parts))
            if text:
                sections.append(Section(text=text, title=PurePosixPath(name).name))
    return sections


def extract_sections(path):
    file_path = Path(path)
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError("unsupported_file_type:%s" % ext)
    size = file_path.stat().st_size
    if size <= 0:
        raise ValueError("empty_file")
    if size > MAX_FILE_BYTES:
        raise ValueError("file_exceeds_50_mib_limit")
    raw = file_path.read_bytes()

    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("PDF 导入需要在本机安装 pypdf；不会使用云端解析") from exc
        reader = PdfReader(__import__("io").BytesIO(raw), strict=False)
        sections = []
        for page_no, page in enumerate(reader.pages, 1):
            text = _clean(page.extract_text() or "")
            if text:
                sections.append(Section(text=text, page=page_no))
        if not sections:
            raise ValueError("scanned_pdf_requires_local_ocr")
        return sections, raw, "pypdf"
    if ext == ".docx":
        with zipfile.ZipFile(__import__("io").BytesIO(raw)) as archive:
            text = _clean(_xml_text(archive.read("word/document.xml"), {"t"}))
        return [Section(text)] if text else [], raw, "stdlib-docx"
    if ext == ".epub":
        return _epub_sections(__import__("io").BytesIO(raw)), raw, "stdlib-epub"
    if ext in {".html", ".htm"}:
        parser = _HTMLText()
        parser.feed(raw.decode("utf-8-sig", errors="replace"))
        text = _clean("".join(parser.parts))
        return [Section(text=text, title=" / ".join(parser.headings[:3]))] if text else [], raw, "stdlib-html"
    if ext == ".xml":
        text = _clean(_xml_text(raw, {"title", "h1", "h2", "h3", "p", "text", "description"}))
    else:
        text = _clean(raw.decode("utf-8-sig", errors="replace"))
    return [Section(text)] if text else [], raw, "stdlib-text"


def _chunks(text):
    body = _clean(text)
    start = 0
    while start < len(body):
        end = min(len(body), start + CHUNK_CHARS)
        if end < len(body):
            candidates = [body.rfind(mark, start + CHUNK_CHARS // 2, end)
                          for mark in ("\n", "。", "！", "？", ". ", ";", "；")]
            boundary = max(candidates)
            if boundary > start:
                end = boundary + 1
        chunk = body[start:end].strip()
        if chunk:
            yield start, end, chunk
        if end >= len(body):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)


def import_file(service, manager, path, *, category="general", topic="", scope_type="global",
                scope_id="", caller="terminal"):
    """将一份本机文件拆成可检索知识条目；不调用任何 LLM 或远端 API。"""
    category = KnowledgeCategory(category).value
    source_path = Path(path).expanduser().resolve()
    sections, raw, parser_name = extract_sections(source_path)
    if not sections:
        raise ValueError("document_contains_no_text")
    digest = hashlib.sha256(raw).hexdigest()
    safe_name = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", source_path.name)[:120] or "document"
    relative = Path("attachments") / digest[:2] / (digest + "_" + safe_name)
    stored_path = Path(manager.data_dir) / relative
    stored_path.parent.mkdir(parents=True, exist_ok=True)
    if not stored_path.exists():
        temp_path = stored_path.with_suffix(stored_path.suffix + ".tmp")
        temp_path.write_bytes(raw)
        os.replace(temp_path, stored_path)

    total_chars = sum(len(section.text) for section in sections)
    imported = duplicate = 0
    for section_index, section in enumerate(sections):
        for chunk_index, (start, end, chunk) in enumerate(_chunks(section.text)):
            page_label = "第%d页" % section.page if section.page else (section.title or "正文")
            title = "%s · %s · %d" % (source_path.stem[:60], page_label, chunk_index + 1)
            metadata = {
                "local_document": True,
                "sha256": digest,
                "file_name": source_path.name,
                "stored_path": str(relative).replace(os.sep, "/"),
                "parser": parser_name,
                "section_index": section_index,
                "section_title": section.title,
                "page": section.page,
                "chunk_index": chunk_index,
                "char_start": start,
                "char_end": end,
                "local_only": True,
            }
            entry = KnowledgeEntry(
                content=chunk,
                category=category,
                topic=str(topic or source_path.stem)[:80],
                title=title,
                summary="",
                source_type=KnowledgeSourceType.DOCUMENT.value,
                status=KnowledgeStatus.UNVERIFIED.value,
                confidence=0.55,
                verification_level=VerificationLevel.SINGLE_SOURCE.value,
                scope_type=scope_type,
                scope_id=scope_id,
                authority="internal",
                metadata=json.dumps(metadata, ensure_ascii=False),
            )
            source = {
                "source_type": KnowledgeSourceType.DOCUMENT.value,
                "origin_id": "%s#section=%d&page=%s&chunk=%d" % (
                    str(relative).replace(os.sep, "/"), section_index,
                    section.page or 0, chunk_index,
                ),
                "name": source_path.name,
                "excerpt": chunk[:2000],
                "authority": "external",
                "metadata": json.dumps(metadata, ensure_ascii=False),
            }
            result = service.add(entry, source=source, caller=caller)
            if result.get("status") == "duplicate":
                duplicate += 1
            else:
                imported += 1
    return {
        "file": source_path.name,
        "sha256": digest,
        "stored_path": str(stored_path),
        "parser": parser_name,
        "characters": total_chars,
        "chunks_added": imported,
        "chunks_duplicate": duplicate,
        "llm_calls": 0,
        "remote_calls": 0,
    }


def import_paths(service, manager, paths, **kwargs):
    results = []
    for raw_path in paths:
        path = Path(raw_path).expanduser()
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        for item in files:
            if item.is_file() and item.suffix.lower() in SUPPORTED:
                try:
                    results.append(import_file(service, manager, item, **kwargs))
                except Exception as exc:
                    results.append({"file": str(item), "error": "%s: %s" % (type(exc).__name__, exc)})
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import local files into Amo Knowledge Center (offline).")
    parser.add_argument("paths", nargs="+", help="local files or directories")
    parser.add_argument("--category", default="general", choices=[item.value for item in KnowledgeCategory])
    parser.add_argument("--topic", default="")
    parser.add_argument("--scope-type", default="global", choices=["global", "private", "group", "module", "user"])
    parser.add_argument("--scope-id", default="")
    args = parser.parse_args(argv)

    from .manager import KnowledgeManager
    from .service import KnowledgeService
    manager = KnowledgeManager()
    state = manager.init()
    if state.value not in {"ready", "degraded"}:
        raise SystemExit("AKC 初始化失败：" + "; ".join(manager.errors or []))
    try:
        service = KnowledgeService(manager, caller="terminal")
        results = import_paths(
            service, manager, args.paths,
            category=args.category, topic=args.topic,
            scope_type=args.scope_type, scope_id=args.scope_id,
        )
        print(json.dumps(results, ensure_ascii=False, indent=2))
    finally:
        manager.close()


if __name__ == "__main__":
    main()
