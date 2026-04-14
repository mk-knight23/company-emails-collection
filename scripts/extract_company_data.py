from __future__ import annotations
import os
import re
import argparse
from pathlib import Path

import pandas as pd
import PyPDF2
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE_DIR = Path(__file__).resolve().parents[1]
PDF_DIR = Path(os.getenv("PDF_DIR", str(BASE_DIR / "company_data_pdfs"))).expanduser().resolve()
OUTPUT_CSV = Path(os.getenv("OUTPUT_CSV", str(BASE_DIR / "merged_companies.csv"))).expanduser().resolve()
FINAL_PDF = Path(os.getenv("FINAL_PDF", str(BASE_DIR / "consolidated_companies.pdf"))).expanduser().resolve()


def extract_text_from_pdf(pdf_path: Path) -> str:
    """Extraction using PyPDF2."""
    text = ""
    try:
        reader = PyPDF2.PdfReader(str(pdf_path))
        for page in reader.pages:
            content = page.extract_text()
            if content:
                text += content + "\n"
    except Exception as error:  # noqa: BLE001
        print(f"Error reading {pdf_path}: {error}")
    return text


def parse_companies(text: str, source_name: str) -> list[dict[str, str]]:
    """Heuristic parsing of company names from text."""
    lines = text.split("\n")
    companies: list[dict[str, str]] = []

    for line in lines:
        line = line.strip()
        if not line:
            continue
        if len(line) < 3:
            continue
        if line.lower() in {"page", "weight(%)", "country", "total", "index", "ibisworld"}:
            continue
        if re.match(r"^\d+$", line):
            continue

        companies.append({"Name": line, "Source": source_name})

    return companies


def run_consolidation() -> None:
    if not PDF_DIR.exists():
        print(f"PDF directory does not exist: {PDF_DIR}")
        return

    all_companies: list[dict[str, str]] = []
    for filename in sorted(PDF_DIR.iterdir()):
        if filename.suffix.lower() != ".pdf":
            continue

        print(f"Processing {filename.name}...")
        text = extract_text_from_pdf(filename)
        comps = parse_companies(text, filename.name)
        all_companies.extend(comps)
        print(f"Found ~{len(comps)} records in {filename.name}")

    df = pd.DataFrame(all_companies)
    if df.empty:
        print("No companies found!")
        return

    initial_count = len(df)
    df = df.drop_duplicates(subset=["Name"])
    print(f"Total Unique Companies: {len(df)} (Reduced from {initial_count})")

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    FINAL_PDF.parent.mkdir(parents=True, exist_ok=True)

    df.to_csv(OUTPUT_CSV, index=False)
    print(f"Saved CSV to {OUTPUT_CSV}")

    doc = SimpleDocTemplate(str(FINAL_PDF), pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()

    elements.append(Paragraph("Consolidated Company Database", styles["Title"]))
    elements.append(Spacer(1, 12))
    elements.append(
        Paragraph(
            (
                "This document contains a merged list of companies extracted from multiple "
                f"industry reports and stock indices. Total Unique Records: {len(df)}"
            ),
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 12))

    preview_df = df.head(1500)
    data = [["#", "Company Name", "Source"]]
    for i, row in enumerate(preview_df.values.tolist()):
        data.append([str(i + 1), str(row[0])[:50], str(row[1])])

    table = Table(data, repeatRows=1, colWidths=[30, 300, 150])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.darkblue),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )

    elements.append(table)
    doc.build(elements)
    print(f"Consolidated PDF generated at {FINAL_PDF}")


if __name__ == "__main__":
    run_consolidation()
