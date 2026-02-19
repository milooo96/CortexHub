"""
DocumentProcessor: PDF text extraction and OCR pipeline.

Strategy per page:
1. Try to extract selectable text with PyMuPDF.
2. If text density is below threshold, render the page to an image and run OCR.
3. Record source_type per page: "pdf_text" or "pdf_ocr".

For plain-text / Markdown / code files: direct UTF-8 decode.
"""

from __future__ import annotations

import io
import logging
import mimetypes
from dataclasses import dataclass, field
from typing import Iterator

logger = logging.getLogger(__name__)


@dataclass
class PageResult:
    page_number: int  # 1-based
    text: str
    source_type: str  # "text" | "pdf_text" | "pdf_ocr"
    char_count: int = 0

    def __post_init__(self) -> None:
        self.char_count = len(self.text)


@dataclass
class ProcessedDocument:
    pages: list[PageResult] = field(default_factory=list)
    ocr_used: bool = False
    mime_type: str = "text/plain"

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text.strip())

    @property
    def total_chars(self) -> int:
        return sum(p.char_count for p in self.pages)


class DocumentProcessor:
    """Stateless document text extractor."""

    def __init__(
        self,
        ocr_enabled: bool = True,
        ocr_languages: str = "eng",
        ocr_dpi: int = 300,
        text_density_threshold: float = 0.1,
    ) -> None:
        self._ocr_enabled = ocr_enabled
        self._ocr_languages = ocr_languages
        self._ocr_dpi = ocr_dpi
        self._density_threshold = text_density_threshold

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def process(self, file_bytes: bytes, filename: str) -> ProcessedDocument:
        """Extract full document content as an in-memory object."""
        mime_type = self._detect_mime(filename)
        pages = list(self.iter_pages(file_bytes, filename))
        ocr_used = any(page.source_type == "pdf_ocr" for page in pages)
        return ProcessedDocument(pages=pages, ocr_used=ocr_used, mime_type=mime_type)

    def total_pages(self, file_bytes: bytes, filename: str) -> int:
        """Return page count for progress reporting."""
        mime_type = self._detect_mime(filename)
        if mime_type != "application/pdf":
            return 1

        try:
            import fitz  # PyMuPDF
        except ImportError:
            return 1

        try:
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            count = len(doc)
            doc.close()
            return max(count, 1)
        except Exception:
            return 1

    def iter_pages(self, file_bytes: bytes, filename: str) -> Iterator[PageResult]:
        """Yield page-level extraction results incrementally."""
        mime_type = self._detect_mime(filename)
        if mime_type == "application/pdf":
            yield from self._iter_pdf_pages(file_bytes)
            return
        yield self._extract_text_page(file_bytes)

    # ------------------------------------------------------------------
    # Text / code / Markdown
    # ------------------------------------------------------------------

    def _extract_text_page(self, file_bytes: bytes) -> PageResult:
        try:
            text = file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            try:
                import chardet

                detected = chardet.detect(file_bytes)
                enc = detected.get("encoding") or "latin-1"
                text = file_bytes.decode(enc, errors="replace")
            except Exception:
                text = file_bytes.decode("latin-1", errors="replace")

        return PageResult(page_number=1, text=text, source_type="text")

    # ------------------------------------------------------------------
    # PDF
    # ------------------------------------------------------------------

    def _iter_pdf_pages(self, file_bytes: bytes) -> Iterator[PageResult]:
        try:
            import fitz  # PyMuPDF
        except ImportError:
            logger.warning("document_processor.pymupdf_missing - falling back to text decode")
            yield self._extract_text_page(file_bytes)
            return

        doc = fitz.open(stream=file_bytes, filetype="pdf")
        try:
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                page_num = page_idx + 1

                # Attempt selectable-text extraction first.
                text = page.get_text("text")
                density = self._text_density(text, page)

                if density >= self._density_threshold or not self._ocr_enabled:
                    source_type = "pdf_text"
                    final_text = text.strip()
                else:
                    # Low density -> OCR.
                    ocr_text = self._ocr_page(page, self._ocr_dpi)
                    if ocr_text.strip():
                        final_text = ocr_text.strip()
                        source_type = "pdf_ocr"
                    else:
                        final_text = text.strip()
                        source_type = "pdf_text"

                yield PageResult(page_number=page_num, text=final_text, source_type=source_type)
        finally:
            doc.close()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _text_density(text: str, page) -> float:
        """Ratio of text characters to page area (pixels^2)."""
        char_count = len(text.strip())
        if char_count == 0:
            return 0.0
        try:
            rect = page.rect
            area = rect.width * rect.height
            if area <= 0:
                return 0.0
            return char_count / area
        except Exception:
            return char_count / 1e6  # safe default

    def _ocr_page(self, page, dpi: int) -> str:
        """Render *page* to an image and run Tesseract OCR."""
        try:
            import pytesseract
            from PIL import Image
        except ImportError:
            logger.warning("document_processor.tesseract_missing")
            return ""

        try:
            # Render at requested DPI.
            matrix = page.get_pixmap(dpi=dpi)
            img_bytes = matrix.tobytes("png")
            img = Image.open(io.BytesIO(img_bytes))
            text = pytesseract.image_to_string(img, lang=self._ocr_languages)
            return text
        except Exception as exc:
            logger.warning("document_processor.ocr_failed page=%d reason=%s", page.number + 1, exc)
            return ""

    @staticmethod
    def _detect_mime(filename: str) -> str:
        mime, _ = mimetypes.guess_type(filename)
        if mime:
            return mime

        lower = filename.lower()
        if lower.endswith(".pdf"):
            return "application/pdf"
        if lower.endswith((".md", ".markdown")):
            return "text/markdown"
        return "text/plain"
