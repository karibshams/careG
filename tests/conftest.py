from __future__ import annotations

import os
from pathlib import Path

import fitz
import openpyxl
import pandas as pd
from PIL import Image, ImageDraw
import pytest
from fastapi.testclient import TestClient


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


def make_scanned_pdf(path: Path) -> Path:
    img = Image.new("RGB", (800, 400), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((30, 30), "Invoice Number: INV-SCAN-01\nTotal: 110.00", fill="black")
    img_path = path.with_suffix(".png")
    img.save(img_path)

    doc = fitz.open()
    page = doc.new_page(width=800, height=400)
    page.insert_image(fitz.Rect(0, 0, 800, 400), filename=str(img_path))
    doc.save(path)
    doc.close()
    return path


def make_image(path: Path, fmt: str) -> Path:
    img = Image.new("RGB", (600, 300), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "Invoice Number: INV-IMG-99\nTotal: 250.00", fill="black")
    img.save(path, format=fmt)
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
