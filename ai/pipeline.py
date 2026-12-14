from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pymupdf as fitz
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageSequence

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".tiff",
    ".tif",
    ".xlsx",
    ".xls",
    ".csv",
}

_INVOICE_HEADER_ALIASES = {
    "invoice_number": {"invoice number", "invoice no", "invoice #", "inv no", "inv #", "invoice_id", "invoice id", "invoice"},
    "invoice_date": {"invoice date", "date", "inv date", "issue date", "billing date"},
    "supplier_name": {"supplier", "supplier name", "vendor", "vendor name", "seller", "from"},
    "customer_name": {"customer", "customer name", "client", "client name", "bill to", "billed to", "buyer"},
    "subtotal": {"subtotal", "sub total", "net amount", "net total"},
    "tax": {"tax", "vat", "gst", "sales tax", "tax amount"},
    "total": {"total", "grand total", "total amount", "amount due", "balance due"},
    "currency": {"currency", "curr", "ccy"},
    "description": {"description", "item", "product", "service", "line item"},
    "quantity": {"quantity", "qty", "units", "count"},
    "unit_price": {"unit price", "price", "rate", "unit cost"},
    "amount": {"amount", "line total", "item amount", "line amount"},
}


class DocumentProcessingError(Exception):
    """Raised when a document cannot be parsed or is corrupted."""


@dataclass
class ExtractedDocument:
    filename: str
    file_type: str
    raw_text: str
    page_count: int = 1
    ocr_used: bool = False
    structured_rows: list[dict[str, Any]] = field(default_factory=list)
    sheet_names: list[str] = field(default_factory=list)
    skipped_sheets: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class DocumentProcessor:
    """Unified OOP document ingestion processor for PDFs, images, Excel, and CSV."""

    def __init__(self, ocr_language: str | None = None, tesseract_cmd: str | None = None) -> None:
        self.ocr_language = ocr_language or os.getenv("OCR_LANGUAGE", "eng")
        self.ocr_config = os.getenv("OCR_CONFIG", "--psm 6").strip()
        cmd = tesseract_cmd if tesseract_cmd is not None else os.getenv("TESSERACT_CMD", "").strip()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd

    @staticmethod
    def _auto_deskew(gray: Image.Image) -> Image.Image:
        """Estimate small skew angle (-10..10 deg) via horizontal projection variance and rotate."""
        arr = np.asarray(gray, dtype=np.uint8)
        if arr.size == 0:
            return gray
        inv = (arr < 180).astype(np.uint8)
        if inv.sum() < 50:
            return gray

        best_angle = 0.0
        best_score = -1.0
        small = Image.fromarray(inv * 255).resize(
            (max(1, gray.width // 3), max(1, gray.height // 3)),
            Image.Resampling.NEAREST,
        )
        for angle in (-6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0):
            rot = small.rotate(angle, expand=False, fillcolor=0)
            proj = np.asarray(rot, dtype=np.float32).sum(axis=1)
            score = float(np.var(proj))
            if score > best_score:
                best_score = score
                best_angle = angle

        if abs(best_angle) > 0.1:
            return gray.rotate(best_angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        return gray

    def preprocess_image(self, image: Image.Image) -> Image.Image:
        """Preprocess image: grayscale, upscale small images, denoise, deskew, contrast, threshold."""
        gray = ImageOps.grayscale(image)
        if gray.width < 1200:
            scale = max(2, int(1200 / max(gray.width, 1)))
            gray = gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.LANCZOS)

        denoised = gray.filter(ImageFilter.MedianFilter(size=3))
        deskewed = self._auto_deskew(denoised)
        contrasted = ImageOps.autocontrast(deskewed)
        sharpened = ImageEnhance.Sharpness(contrasted).enhance(1.4)
        arr = np.asarray(sharpened, dtype=np.uint8)
        thresh = int(max(90, min(190, np.mean(arr) * 0.85)))
        return sharpened.point(lambda p: 255 if p > thresh else 0, mode="1").convert("L")

    def run_ocr(self, image: Image.Image) -> str:
        """Run layout-aware Tesseract OCR on a preprocessed PIL image."""
        processed = self.preprocess_image(image)
        try:
            return pytesseract.image_to_string(
                processed, lang=self.ocr_language, config=self.ocr_config
            ).strip()
        except pytesseract.TesseractNotFoundError as exc:
            raise DocumentProcessingError(
                "Tesseract OCR binary not found. Install tesseract-ocr or set TESSERACT_CMD."
            ) from exc
        except Exception as exc:
            raise DocumentProcessingError(f"OCR processing failed: {exc}") from exc

    @staticmethod
    def _extract_page_text_layout(page) -> str:
        """Group PDF words by horizontal baseline so table columns stay on one row."""
        words = page.get_text("words") or []
        if not words:
            return (page.get_text("text") or "").strip()

        words.sort(key=lambda w: (round(w[1] / 5.0), w[0]))
        lines: list[list[tuple[float, str]]] = []
        current_y: float | None = None
        for x0, y0, _x1, _y1, word, *_ in words:
            if current_y is None or abs(y0 - current_y) > 5.0:
                lines.append([(x0, word)])
                current_y = y0
            else:
                lines[-1].append((x0, word))

        return "\n".join(
            " ".join(w for _, w in sorted(row, key=lambda item: item[0]))
            for row in lines
        ).strip()

    def process_pdf(self, path: Path) -> ExtractedDocument:
        try:
            doc = fitz.open(path)
        except Exception as exc:
            raise DocumentProcessingError(f"Corrupted or unreadable PDF: {exc}") from exc

        page_texts: list[str] = []
        ocr_used = False
        warnings: list[str] = []

        try:
            page_count = len(doc)
            if page_count == 0:
                raise DocumentProcessingError("PDF contains zero pages.")

            for idx in range(page_count):
                page = doc[idx]
                text = self._extract_page_text_layout(page)
                if len(text) < 20:
                    pix = page.get_pixmap(dpi=200)
                    mode = "RGBA" if pix.alpha else "RGB"
                    img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
                    del pix
                    try:
                        ocr_text = self.run_ocr(img)
                        if ocr_text:
                            text = ocr_text
                            ocr_used = True
                    except DocumentProcessingError as exc:
                        warnings.append(f"Page {idx + 1} OCR skipped: {exc}")
                    finally:
                        img.close()
                page_texts.append(f"--- Page {idx + 1} ---\n{text}")
        finally:
            doc.close()

        return ExtractedDocument(
            filename=path.name,
            file_type="pdf",
            raw_text="\n\n".join(page_texts).strip(),
            page_count=page_count,
            ocr_used=ocr_used,
            warnings=warnings,
        )

    def process_image(self, path: Path, ext: str) -> ExtractedDocument:
        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                texts: list[str] = []
                frames = 0
                for idx, frame in enumerate(ImageSequence.Iterator(img)):
                    frames += 1
                    frame_copy = frame.copy()
                    try:
                        frame_text = self.run_ocr(frame_copy)
                    finally:
                        frame_copy.close()
                    if frame_text:
                        texts.append(f"--- Page {idx + 1} ---\n{frame_text}" if idx > 0 else frame_text)
        except DocumentProcessingError:
            raise
        except Exception as exc:
            raise DocumentProcessingError(f"Corrupted or unreadable image: {exc}") from exc

        return ExtractedDocument(
            filename=path.name,
            file_type=ext.lstrip("."),
            raw_text="\n\n".join(texts).strip(),
            page_count=max(frames, 1),
            ocr_used=True,
        )

    @staticmethod
    def _canonical_header(col_name: Any) -> str:
        cleaned = str(col_name or "").strip().lower().replace("_", " ").replace("-", " ")
        cleaned = " ".join(cleaned.split())
        for canonical, aliases in _INVOICE_HEADER_ALIASES.items():
            if cleaned in aliases:
                return canonical
        return cleaned

    @classmethod
    def _has_invoice_columns(cls, columns: list[Any]) -> bool:
        mapped = {cls._canonical_header(c) for c in columns}
        core_hits = mapped & {"invoice_number", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency", "invoice_date"}
        return len(core_hits) >= 2 and bool(mapped & {"invoice_number", "total", "supplier_name"})

    @classmethod
    def _promote_header_row(cls, df: pd.DataFrame) -> pd.DataFrame | None:
        """Handle extra leading blank/title rows by finding the real invoice header row."""
        clean = df.dropna(how="all").copy()
        if clean.empty:
            return None
        if cls._has_invoice_columns(list(clean.columns)):
            return clean

        for pos in range(min(6, len(clean))):
            candidate_headers = [str(v).strip() for v in clean.iloc[pos].tolist()]
            if cls._has_invoice_columns(candidate_headers):
                sub = clean.iloc[pos + 1 :].copy()
                sub.columns = candidate_headers
                return sub.dropna(how="all")
        return None

    @classmethod
    def _normalize_dataframe(cls, df: pd.DataFrame, sheet_name: str) -> tuple[list[dict[str, Any]], str] | None:
        clean_df = cls._promote_header_row(df)
        if clean_df is None or clean_df.empty:
            return None

        clean_df.columns = [str(c).strip() for c in clean_df.columns]
        rows: list[dict[str, Any]] = []
        for record in clean_df.to_dict(orient="records"):
            normalized = {
                k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v))
                for k, v in record.items()
            }
            normalized["_sheet"] = sheet_name
            rows.append(normalized)
        text_block = f"--- Sheet: {sheet_name} ---\n{clean_df.to_string(index=False)}"
        return rows, text_block

    def process_spreadsheet(self, path: Path, ext: str) -> ExtractedDocument:
        all_rows: list[dict[str, Any]] = []
        text_blocks: list[str] = []
        sheet_names: list[str] = []
        skipped_sheets: list[str] = []

        try:
            if ext == ".csv":
                try:
                    df = pd.read_csv(path, encoding="utf-8")
                except UnicodeDecodeError:
                    df = pd.read_csv(path, encoding="latin-1")
                res = self._normalize_dataframe(df, "csv")
                if res:
                    rows, block = res
                    all_rows.extend(rows)
                    text_blocks.append(block)
                    sheet_names.append("csv")
                else:
                    skipped_sheets.append("csv")
            else:
                engine = "openpyxl" if ext == ".xlsx" else "xlrd"
                sheets = pd.read_excel(path, sheet_name=None, engine=engine)
                for name, df in sheets.items():
                    sname = str(name)
                    res = self._normalize_dataframe(df, sname)
                    if res:
                        sheet_names.append(sname)
                        rows, block = res
                        all_rows.extend(rows)
                        text_blocks.append(block)
                    else:
                        skipped_sheets.append(sname)
        except Exception as exc:
            raise DocumentProcessingError(f"Corrupted or unreadable spreadsheet ({ext}): {exc}") from exc

        return ExtractedDocument(
            filename=path.name,
            file_type=ext.lstrip("."),
            raw_text="\n\n".join(text_blocks).strip(),
            page_count=max(len(sheet_names) + len(skipped_sheets), 1),
            ocr_used=False,
            structured_rows=all_rows,
            sheet_names=sheet_names,
            skipped_sheets=skipped_sheets,
        )

    def extract(self, file_path: str | Path) -> ExtractedDocument:
        """Ingest PDF, image, Excel, or CSV files and return normalized text and metadata."""
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            raise DocumentProcessingError(f"File does not exist: {path}")
        if path.stat().st_size == 0:
            raise DocumentProcessingError("Uploaded file is empty (0 bytes).")

        ext = path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise DocumentProcessingError(f"Unsupported file format: {ext}")

        if ext == ".pdf":
            return self.process_pdf(path)
        if ext in {".jpg", ".jpeg", ".png", ".tiff", ".tif"}:
            return self.process_image(path, ext)
        return self.process_spreadsheet(path, ext)
