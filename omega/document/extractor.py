"""
Document Extractor for Omega.

Handles multi-format document reading and text extraction:
- PDF (pypdf: page numbers, encryption check, scanned PDF detection)
- DOCX (python-docx: headings, paragraphs, tables)
- PPTX (stdlib zipfile + XML: slides, tables, speaker notes)
- TXT, Markdown, code, and structured text files (multi-encoding)

Local-only, privacy-preserving, memory-safe.
"""

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, List, Any, Optional
from jarvis.logger import setup_logger

logger = setup_logger("omega.document.extractor")

SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown",
    ".py", ".js", ".ts", ".tsx", ".json", ".csv",
    ".html", ".htm", ".xml", ".yaml", ".yml", ".rs",
    ".cpp", ".c", ".h", ".java", ".go", ".sql", ".sh", ".bat", ".ps1"
}


class DocumentExtractionError(Exception):
    """Raised when document extraction fails with a clear, user-facing reason."""
    pass


class DocumentExtractor:
    """Extracts structured text and metadata from local documents."""

    @staticmethod
    def is_supported(file_path: str) -> bool:
        ext = os.path.splitext(file_path)[1].lower()
        return ext in SUPPORTED_EXTENSIONS

    @classmethod
    def extract(cls, file_path: str) -> Dict[str, Any]:
        """
        Extract text, structure, and metadata from the document at file_path.

        Returns a dictionary:
        {
            "path": str,
            "name": str,
            "ext": str,
            "size_bytes": int,
            "mtime": float,
            "pages": List[Dict[str, Any]],
            "total_pages": int,
            "full_text": str,
            "char_count": int,
            "word_count": int,
            "is_scanned": bool,
            "is_encrypted": bool,
            "error": Optional[str]
        }
        """
        norm_path = os.path.normpath(file_path)
        if not os.path.exists(norm_path):
            raise DocumentExtractionError(f"File not found: '{norm_path}'")

        if os.path.isdir(norm_path):
            raise DocumentExtractionError(f"Target is a directory, not a document: '{norm_path}'")

        ext = os.path.splitext(norm_path)[1].lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise DocumentExtractionError(
                f"Unsupported file format '{ext}'. Supported formats: PDF, DOCX, PPTX, TXT, Markdown, and source code files."
            )

        try:
            stat = os.stat(norm_path)
            size_bytes = stat.st_size
            mtime = stat.st_mtime
        except Exception as e:
            raise DocumentExtractionError(f"Cannot access file metadata: {e}")

        # Check for empty file
        if size_bytes == 0:
            return {
                "path": norm_path,
                "name": os.path.basename(norm_path),
                "ext": ext,
                "size_bytes": 0,
                "mtime": mtime,
                "pages": [],
                "total_pages": 0,
                "full_text": "",
                "char_count": 0,
                "word_count": 0,
                "is_scanned": False,
                "is_encrypted": False,
                "error": "The document is completely empty (0 bytes)."
            }

        if ext == ".pdf":
            return cls._extract_pdf(norm_path, size_bytes, mtime)
        elif ext == ".docx":
            return cls._extract_docx(norm_path, size_bytes, mtime)
        elif ext == ".pptx":
            return cls._extract_pptx(norm_path, size_bytes, mtime)
        else:
            return cls._extract_text_file(norm_path, ext, size_bytes, mtime)

    @classmethod
    def _extract_pdf(cls, file_path: str, size_bytes: int, mtime: float) -> Dict[str, Any]:
        """Extract pages and text from PDF using pypdf."""
        name = os.path.basename(file_path)
        try:
            import pypdf
        except ImportError:
            raise DocumentExtractionError("PDF reader engine (pypdf) is not installed in the environment.")

        try:
            reader = pypdf.PdfReader(file_path)
        except Exception as e:
            logger.error(f"Failed to open PDF '{file_path}': {e}")
            raise DocumentExtractionError(f"Could not read PDF: The document appears to be corrupted, damaged, or unreadable ({e}).")

        # Check encryption
        is_encrypted = False
        try:
            if reader.is_encrypted:
                is_encrypted = True
                # Attempt empty password decryption
                decrypted = reader.decrypt("")
                if decrypted == 0:
                    return {
                        "path": file_path,
                        "name": name,
                        "ext": ".pdf",
                        "size_bytes": size_bytes,
                        "mtime": mtime,
                        "pages": [],
                        "total_pages": 0,
                        "full_text": "",
                        "char_count": 0,
                        "word_count": 0,
                        "is_scanned": False,
                        "is_encrypted": True,
                        "error": "This PDF is password-protected. Please decrypt or unlock the file before analysis."
                    }
        except Exception as e:
            logger.warning(f"Encryption check warning on '{file_path}': {e}")

        pages: List[Dict[str, Any]] = []
        total_pages = len(reader.pages)
        full_text_parts: List[str] = []
        total_chars = 0

        for idx, page in enumerate(reader.pages):
            page_num = idx + 1
            try:
                page_text = page.extract_text() or ""
                # Clean up excessive null bytes or control characters
                clean_page = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", page_text).strip()
            except Exception as e:
                logger.warning(f"Error extracting page {page_num} of '{file_path}': {e}")
                clean_page = f"[Page {page_num}: text extraction error]"

            char_len = len(clean_page)
            total_chars += char_len
            pages.append({
                "page": page_num,
                "text": clean_page,
                "char_count": char_len
            })
            if clean_page:
                full_text_parts.append(f"--- [Page {page_num}] ---\n{clean_page}")

        full_text = "\n\n".join(full_text_parts).strip()
        word_count = len(full_text.split()) if full_text else 0

        # Scanned PDF detection: if multiple pages have almost no text
        is_scanned = False
        error = None
        if total_pages > 0 and total_chars < 50:
            is_scanned = True
            error = (
                f"This PDF ({total_pages} page{'s' if total_pages != 1 else ''}) appears to be a scanned image "
                "or contains no extractable text. Scanned PDFs require Optical Character Recognition (OCR), "
                "which is not currently available for this file."
            )

        return {
            "path": file_path,
            "name": name,
            "ext": ".pdf",
            "size_bytes": size_bytes,
            "mtime": mtime,
            "pages": pages,
            "total_pages": total_pages,
            "full_text": full_text,
            "char_count": total_chars,
            "word_count": word_count,
            "is_scanned": is_scanned,
            "is_encrypted": is_encrypted,
            "error": error
        }

    @classmethod
    def _extract_docx(cls, file_path: str, size_bytes: int, mtime: float) -> Dict[str, Any]:
        """Extract structured paragraphs, headings, and tables from DOCX using python-docx."""
        name = os.path.basename(file_path)
        try:
            import docx
        except ImportError:
            raise DocumentExtractionError("DOCX reader engine (python-docx) is not installed in the environment.")

        try:
            doc = docx.Document(file_path)
        except Exception as e:
            logger.error(f"Failed to open DOCX '{file_path}': {e}")
            raise DocumentExtractionError(f"Could not read DOCX: The document appears to be corrupted or invalid ({e}).")

        sections: List[Dict[str, Any]] = []
        full_text_parts: List[str] = []
        current_heading = "Introduction"
        current_section_lines: List[str] = []

        for p in doc.paragraphs:
            text = p.text.strip()
            if not text:
                continue

            style_name = p.style.name if p.style else ""
            if style_name.startswith("Heading") or style_name.startswith("Title"):
                # Flush previous section
                if current_section_lines:
                    sections.append({
                        "section": current_heading,
                        "text": "\n".join(current_section_lines)
                    })
                    current_section_lines = []
                current_heading = text
                heading_level = 1
                match = re.search(r"\d+", style_name)
                if match:
                    heading_level = min(int(match.group(0)), 4)
                prefix = "#" * heading_level
                formatted = f"{prefix} {text}"
                full_text_parts.append(formatted)
            else:
                current_section_lines.append(text)
                full_text_parts.append(text)

        # Flush final section
        if current_section_lines:
            sections.append({
                "section": current_heading,
                "text": "\n".join(current_section_lines)
            })

        # Also extract tables if present
        table_parts: List[str] = []
        for t_idx, table in enumerate(doc.tables):
            rows_data = []
            for row in table.rows:
                row_cells = [cell.text.strip() for cell in row.cells]
                rows_data.append(" | ".join(row_cells))
            if rows_data:
                table_md = "\n".join(rows_data)
                table_parts.append(f"--- [Table {t_idx + 1}] ---\n{table_md}")

        if table_parts:
            full_text_parts.append("\n\n" + "\n\n".join(table_parts))

        full_text = "\n\n".join(full_text_parts).strip()
        total_chars = len(full_text)
        word_count = len(full_text.split()) if full_text else 0

        # Treat sections as pages for unified downstream chunking
        pages = [
            {"page": idx + 1, "section": sec["section"], "text": sec["text"], "char_count": len(sec["text"])}
            for idx, sec in enumerate(sections)
        ] if sections else [{"page": 1, "text": full_text, "char_count": total_chars}]

        return {
            "path": file_path,
            "name": name,
            "ext": ".docx",
            "size_bytes": size_bytes,
            "mtime": mtime,
            "pages": pages,
            "total_pages": len(pages),
            "full_text": full_text,
            "char_count": total_chars,
            "word_count": word_count,
            "is_scanned": False,
            "is_encrypted": False,
            "error": None if total_chars > 0 else "The DOCX document contains no readable text."
        }

    @classmethod
    def _extract_pptx(cls, file_path: str, size_bytes: int, mtime: float) -> Dict[str, Any]:
        """Extract text from PowerPoint PPTX slides and speaker notes using stdlib zipfile + XML."""
        name = os.path.basename(file_path)

        def _slide_num(zip_name: str, prefix: str) -> int:
            m = re.search(rf"{prefix}(\d+)\.xml$", zip_name)
            return int(m.group(1)) if m else 0

        def _extract_xml_paragraphs(xml_bytes: bytes) -> List[str]:
            root = ET.fromstring(xml_bytes)
            paragraphs: List[str] = []
            # DrawingML paragraphs <a:p> contain text runs <a:t>
            for elem in root.iter():
                if elem.tag.endswith("}p") or elem.tag == "p":
                    runs = [
                        t.text for t in elem.iter()
                        if (t.tag.endswith("}t") or t.tag == "t") and t.text
                    ]
                    line = "".join(runs).strip()
                    if line:
                        paragraphs.append(line)
            return paragraphs

        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                slide_entries = sorted(
                    [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
                    key=lambda n: _slide_num(n, r"slide"),
                )
                notes_map = {
                    _slide_num(n, r"notesSlide"): n
                    for n in zf.namelist()
                    if re.match(r"^ppt/notesSlides/notesSlide\d+\.xml$", n)
                }

                pages: List[Dict[str, Any]] = []
                full_text_parts: List[str] = []
                total_chars = 0

                for idx, slide_name in enumerate(slide_entries):
                    s_num = _slide_num(slide_name, r"slide") or (idx + 1)
                    slide_lines = _extract_xml_paragraphs(zf.read(slide_name))

                    notes_name = notes_map.get(s_num)
                    if notes_name:
                        try:
                            note_lines = _extract_xml_paragraphs(zf.read(notes_name))
                            # Skip pure slide-number tokens on notes pages if alone
                            meaningful_notes = [ln for ln in note_lines if not ln.isdigit()]
                            if meaningful_notes:
                                slide_lines.append("[Speaker Notes] " + " ".join(meaningful_notes))
                        except Exception:
                            pass

                    slide_text = "\n".join(slide_lines).strip()
                    clean_slide = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", slide_text).strip()
                    char_len = len(clean_slide)
                    total_chars += char_len
                    pages.append({
                        "page": s_num,
                        "section": f"Slide {s_num}",
                        "text": clean_slide,
                        "char_count": char_len,
                    })
                    if clean_slide:
                        full_text_parts.append(f"--- [Slide {s_num}] ---\n{clean_slide}")

        except zipfile.BadZipFile as e:
            logger.error(f"Invalid PPTX archive '{file_path}': {e}")
            raise DocumentExtractionError(
                "Could not read PPTX: The presentation appears to be corrupted, invalid, or password-protected."
            )
        except Exception as e:
            logger.error(f"Failed to read PPTX '{file_path}': {e}")
            raise DocumentExtractionError(f"Could not read PPTX presentation ({e}).")

        total_pages = len(pages)
        full_text = "\n\n".join(full_text_parts).strip()
        word_count = len(full_text.split()) if full_text else 0

        error = None
        is_scanned = False
        if total_pages == 0 or total_chars == 0:
            is_scanned = total_pages > 0
            error = (
                "This PowerPoint presentation contains no extractable text "
                "(slides may consist only of embedded images, which require OCR)."
            )

        return {
            "path": file_path,
            "name": name,
            "ext": ".pptx",
            "size_bytes": size_bytes,
            "mtime": mtime,
            "pages": pages,
            "total_pages": total_pages,
            "full_text": full_text,
            "char_count": total_chars,
            "word_count": word_count,
            "is_scanned": is_scanned,
            "is_encrypted": False,
            "error": error,
        }

    @classmethod
    def _extract_text_file(cls, file_path: str, ext: str, size_bytes: int, mtime: float) -> Dict[str, Any]:
        """Extract text from plain text, Markdown, or source code files with encoding fallbacks."""
        name = os.path.basename(file_path)
        content = ""
        encodings = ["utf-8", "utf-8-sig", "cp1252", "latin-1"]

        for enc in encodings:
            try:
                with open(file_path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except (UnicodeDecodeError, Exception):
                continue

        if not content and size_bytes > 0:
            try:
                with open(file_path, "rb") as f:
                    raw = f.read()
                content = raw.decode("utf-8", errors="replace")
            except Exception as e:
                raise DocumentExtractionError(f"Could not read text file '{name}': {e}")

        clean_text = content.strip()
        total_chars = len(clean_text)
        word_count = len(clean_text.split()) if clean_text else 0

        # Synthesize virtual pages based on heading or paragraph splits
        paragraphs = [p.strip() for p in clean_text.split("\n\n") if p.strip()]
        pages = [{"page": 1, "text": clean_text, "char_count": total_chars}]

        return {
            "path": file_path,
            "name": name,
            "ext": ext,
            "size_bytes": size_bytes,
            "mtime": mtime,
            "pages": pages,
            "total_pages": 1,
            "full_text": clean_text,
            "char_count": total_chars,
            "word_count": word_count,
            "is_scanned": False,
            "is_encrypted": False,
            "error": None if total_chars > 0 else "The file contains no text."
        }
