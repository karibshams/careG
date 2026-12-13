from __future__ import annotations

import os
from pathlib import Path

import openpyxl
import pandas as pd
import pymupdf as fitz
import xlwt
from PIL import Image
import pytest


@pytest.fixture()
def tmp_env(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "test_careg.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local-hash")
    return tmp_path


def make_digital_pdf(path: Path, pages: list[str]) -> Path:
    doc = fitz.open()
    for content in pages:
        page = doc.new_page()
        page.insert_text((50, 60), content, fontsize=11)
    doc.save(path)
    doc.close()
    return path


def make_scanned_pdf(path: Path, text: str = "Invoice Number: INV-SCAN-01\nTotal: 110.00") -> Path:
    src = fitz.open()
    page = src.new_page(width=800, height=400)
    page.insert_text((40, 80), text, fontsize=18)
    pix = page.get_pixmap(dpi=200)
    img_path = path.with_suffix(".png")
    pix.save(img_path)
    src.close()

    doc = fitz.open()
    p = doc.new_page(width=800, height=400)
    p.insert_image(fitz.Rect(0, 0, 800, 400), filename=str(img_path))
    doc.save(path)
    doc.close()
    return path


def make_image(path: Path, fmt: str, text: str = "Invoice Number: INV-IMG-99\nTotal: 250.00") -> Path:
    src = fitz.open()
    page = src.new_page(width=800, height=400)
    page.insert_text((40, 80), text, fontsize=18)
    pix = page.get_pixmap(dpi=200)
    mode = "RGBA" if pix.alpha else "RGB"
    img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
    if fmt.upper() == "JPEG" and img.mode != "RGB":
        img = img.convert("RGB")
    img.save(path, format=fmt)
    src.close()
    return path


def make_xls(path: Path, sheets: dict[str, list[dict]]) -> Path:
    wb = xlwt.Workbook()
    for name, rows in sheets.items():
        ws = wb.add_sheet(name)
        if rows:
            headers = list(rows[0].keys())
            for c, h in enumerate(headers):
                ws.write(0, c, h)
            for r_idx, row in enumerate(rows, start=1):
                for c, h in enumerate(headers):
                    ws.write(r_idx, c, row.get(h))
    wb.save(str(path))
    return path


def make_xlsx(path: Path, sheets: dict[str, list[dict]]) -> Path:
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name)
        ws.title = name
        first = False
        if rows:
            headers = list(rows[0].keys())
            ws.append(headers)
            for row in rows:
                ws.append([row.get(h) for h in headers])
    wb.save(path)
    return path


def make_csv(path: Path, rows: list[dict]) -> Path:
    pd.DataFrame(rows).to_csv(path, index=False)
    return path
