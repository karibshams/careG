from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf as fitz
import pandas as pd
import pytesseract
from PIL import Image, ImageEnhance, ImageOps, ImageSequence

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
    warnings: list[str] = field(default_factory=list)


class DocumentProcessor:
    """Unified OOP document ingestion processor for PDFs, images, Excel, and CSV."""

    def __init__(self, ocr_language: str | None = None, tesseract_cmd: str | None = None) -> None:
        self.ocr_language = ocr_language or os.getenv("OCR_LANGUAGE", "eng")
        cmd = tesseract_cmd if tesseract_cmd is not None else os.getenv("TESSERACT_CMD", "").strip()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd

    def preprocess_image(self, image: Image.Image) -> Image.Image:
        """Enhance poor-quality or low-contrast images before running OCR."""
        gray = ImageOps.grayscale(image)
        width, height = gray.size
        if width < 1000:
            scale = max(2, int(1000 / max(width, 1)))
            gray = gray.resize((width * scale, height * scale), Image.Resampling.LANCZOS)
        contrasted = ImageOps.autocontrast(gray)
        sharpened = ImageEnhance.Sharpness(contrasted).enhance(1.5)
        return sharpened.point(lambda p: 255 if p > 150 else 0, mode="1").convert("L")

    def run_ocr(self, image: Image.Image) -> str:
        """Run Tesseract OCR on a preprocessed PIL image."""
        processed = self.preprocess_image(image)
        try:
            return pytesseract.image_to_string(processed, lang=self.ocr_language).strip()
        except pytesseract.TesseractNotFoundError as exc:
            raise DocumentProcessingError(
                "Tesseract OCR binary not found. Install tesseract-ocr or set TESSERACT_CMD."
            ) from exc
        except Exception as exc:
            raise DocumentProcessingError(f"OCR processing failed: {exc}") from exc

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
                text = (page.get_text("text") or "").strip()
                if len(text) < 20:
                    pix = page.get_pixmap(dpi=200)
                    mode = "RGBA" if pix.alpha else "RGB"
                    img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
                    try:
                        ocr_text = self.run_ocr(img)
                        if ocr_text:
                            text = ocr_text
                            ocr_used = True
                    except DocumentProcessingError as exc:
                        warnings.append(f"Page {idx + 1} OCR skipped: {exc}")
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
                    frame_text = self.run_ocr(frame.copy())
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
    def _normalize_dataframe(df: pd.DataFrame, sheet_name: str) -> tuple[list[dict[str, Any]], str]:
        clean_df = df.dropna(how="all").copy()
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

        try:
            if ext == ".csv":
                try:
                    df = pd.read_csv(path, encoding="utf-8")
                except UnicodeDecodeError:
                    df = pd.read_csv(path, encoding="latin-1")
                rows, block = self._normalize_dataframe(df, "csv")
                all_rows.extend(rows)
                text_blocks.append(block)
                sheet_names.append("csv")
            else:
                engine = "openpyxl" if ext == ".xlsx" else "xlrd"
                sheets = pd.read_excel(path, sheet_name=None, engine=engine)
                for name, df in sheets.items():
                    sheet_names.append(str(name))
                    rows, block = self._normalize_dataframe(df, str(name))
                    all_rows.extend(rows)
                    text_blocks.append(block)
        except Exception as exc:
            raise DocumentProcessingError(f"Corrupted or unreadable spreadsheet ({ext}): {exc}") from exc

        return ExtractedDocument(
            filename=path.name,
            file_type=ext.lstrip("."),
            raw_text="\n\n".join(text_blocks).strip(),
            page_count=max(len(sheet_names), 1),
            ocr_used=False,
            structured_rows=all_rows,
            sheet_names=sheet_names,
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
