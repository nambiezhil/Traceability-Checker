import io
import re
from collections import defaultdict
from typing import List, Optional

import pandas as pd
import pdfplumber
from docx import Document
from openpyxl import load_workbook
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlmodel import select

from .database import get_session, init_db
from .models import Requirement, TestCase, TraceLink
from .schemas import RequirementCreate, TestCaseCreate, TraceLinkCreate

app = FastAPI(title="Traceability Checker", version="0.1.0")

# Allow the Next.js app to reach the API in local dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.post("/requirements", response_model=Requirement)
def create_requirement(payload: RequirementCreate) -> Requirement:
    with get_session() as session:
        existing = session.exec(select(Requirement).where(Requirement.key == payload.key)).first()
        if existing:
            raise HTTPException(status_code=400, detail="Requirement key already exists")
        requirement = Requirement(**payload.model_dump())
        session.add(requirement)
        session.commit()
        session.refresh(requirement)
        return requirement


@app.get("/requirements", response_model=List[Requirement])
def list_requirements() -> List[Requirement]:
    with get_session() as session:
        requirements = session.exec(select(Requirement)).all()
        return requirements


@app.post("/test-cases", response_model=TestCase)
def create_test_case(payload: TestCaseCreate) -> TestCase:
    with get_session() as session:
        existing = session.exec(select(TestCase).where(TestCase.key == payload.key)).first()
        if existing:
            raise HTTPException(status_code=400, detail="Test case key already exists")
        test_case = TestCase(**payload.model_dump())
        session.add(test_case)
        session.commit()
        session.refresh(test_case)
        return test_case


@app.get("/test-cases", response_model=List[TestCase])
def list_test_cases() -> List[TestCase]:
    with get_session() as session:
        test_cases = session.exec(select(TestCase)).all()
        return test_cases


@app.post("/trace-links", response_model=TraceLink)
def create_trace_link(payload: TraceLinkCreate) -> TraceLink:
    with get_session() as session:
        requirement = session.exec(select(Requirement).where(Requirement.key == payload.requirement_key)).first()
        if not requirement:
            raise HTTPException(status_code=404, detail="Requirement not found")

        test_case = session.exec(select(TestCase).where(TestCase.key == payload.test_case_key)).first()
        if not test_case:
            raise HTTPException(status_code=404, detail="Test case not found")

        existing = session.exec(
            select(TraceLink).where(
                TraceLink.requirement_id == requirement.id, TraceLink.test_case_id == test_case.id
            )
        ).first()
        if existing:
            return existing

        link = TraceLink(requirement_id=requirement.id, test_case_id=test_case.id)
        session.add(link)
        session.commit()
        session.refresh(link)
        return link


@app.get("/traceability/matrix")
def get_traceability_matrix():
    with get_session() as session:
        requirements = session.exec(select(Requirement)).all()
        test_cases = session.exec(select(TestCase)).all()
        links = session.exec(select(TraceLink)).all()

        tests_by_requirement: dict[int, list[TestCase]] = defaultdict(list)
        test_lookup = {tc.id: tc for tc in test_cases}
        for link in links:
            test_case = test_lookup.get(link.test_case_id)
            if test_case:
                tests_by_requirement[link.requirement_id].append(test_case)

        matrix = []
        for req in requirements:
            matrix.append(
                {
                    "requirement": req,
                    "tests": tests_by_requirement.get(req.id or -1, []),
                }
            )
        return matrix


@app.get("/coverage")
def get_coverage_summary():
    with get_session() as session:
        requirements = session.exec(select(Requirement)).all()
        links = session.exec(select(TraceLink)).all()
        if not requirements:
            return {
                "total_requirements": 0,
                "covered_requirements": 0,
                "coverage_percent": 0,
                "missing_requirements": [],
            }

        covered_requirement_ids = {link.requirement_id for link in links}
        missing = [req.key for req in requirements if req.id not in covered_requirement_ids]
        covered = len(requirements) - len(missing)
        coverage_percent = round((covered / len(requirements)) * 100, 2)

        return {
            "total_requirements": len(requirements),
            "covered_requirements": covered,
            "coverage_percent": coverage_percent,
            "missing_requirements": missing,
        }


# --- Traceability checker based on uploaded documents ---


def _format_to_regex(req_format: str) -> re.Pattern[str]:
    """
    Translate a user-provided requirement ID format into a regex.

    Convention: '$' represents one or more digits. All other characters are treated literally.
    Example: 'SG_$_TSR_$$' -> r"SG_\\d+_TSR_\\d+"
    """
    parts: list[str] = []
    i = 0
    while i < len(req_format):
        char = req_format[i]
        if char == "$":
            # collapse consecutive $ into a single digit pattern
            while i < len(req_format) and req_format[i] == "$":
                i += 1
            parts.append(r"\d+")
            continue
        parts.append(re.escape(char))
        i += 1

    inner = "".join(parts)
    # Boundaries avoid partial matches (letters/digits/underscore are considered part of an ID)
    pattern = rf"(?<![A-Za-z0-9_])({inner})(?![A-Za-z0-9_])"
    return re.compile(pattern)


def _extract_ids_from_text(text: str, pattern: re.Pattern[str]) -> set[str]:
    return {match.group(1) for match in pattern.finditer(text)}


def _decode_bytes(data: bytes) -> str:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("latin-1", errors="ignore")


def _read_uploaded_text_from_bytes(name: str, raw: bytes, sheet_name: Optional[str] = None) -> str:
    name = (name or "").lower()

    # Excel files: read all cells as text. Accept optional sheet_name to read a specific sheet.
    if name.endswith(".xlsx") or name.endswith(".xls"):
        try:
            # If a sheet name is provided, pass it through to pandas. If the sheet_name
            # resolves to a single DataFrame, handle it; if it returns a dict, flatten all.
            df = pd.read_excel(io.BytesIO(raw), engine="openpyxl", sheet_name=sheet_name)
            if isinstance(df, dict):
                # multiple sheets returned as dict of DataFrames
                parts: list[str] = []
                for d in df.values():
                    parts.extend(d.astype(str).fillna("").values.flatten())
                return "\n".join(parts)
            else:
                return "\n".join(df.astype(str).fillna("").values.flatten())
        except Exception:
            return _decode_bytes(raw)

    # Word documents
    if name.endswith(".docx"):
        try:
            doc = Document(io.BytesIO(raw))
            paras = [p.text for p in doc.paragraphs]
            tables = []
            for table in doc.tables:
                for row in table.rows:
                    tables.append(" ".join(cell.text for cell in row.cells))
            return "\n".join(paras + tables)
        except Exception:
            return _decode_bytes(raw)

    # PDF documents
    if name.endswith(".pdf"):
        try:
            text_chunks: list[str] = []
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                for page in pdf.pages:
                    text = page.extract_text() or ""
                    text_chunks.append(text)
            return "\n".join(text_chunks)
        except Exception:
            return _decode_bytes(raw)

    # Fallback: treat as text
    return _decode_bytes(raw)


def _extract_ids_and_cells_from_work_product(
    name: str, raw: bytes, patterns: list[re.Pattern[str]], sheet_name: Optional[str] = None
) -> tuple[list[str], dict[str, str], list[set[str]]]:
    """
    Read the uploaded work product and return:
      - sorted_ids_list
      - mapping id -> comma-separated cell addresses (only for Excel)
      - ids_per_pattern (aligned to `patterns`)
    If the file is an Excel workbook, iterate cells (in the given sheet or all sheets) and record cell coordinates where matches are found.
    For non-excel files, fall back to plain text extraction and return empty cell mappings.
    """
    name = (name or "").lower()

    cells_map: dict[str, set[str]] = defaultdict(set)
    ids_per_pattern: list[set[str]] = [set() for _ in patterns]

    if name.endswith(".xlsx") or name.endswith(".xls"):
        try:
            wb = load_workbook(filename=io.BytesIO(raw), data_only=True, read_only=True)
            sheets = [wb[sheet_name]] if sheet_name and sheet_name in wb.sheetnames else [wb[s] for s in wb.sheetnames]
            for ws in sheets:
                for row in ws.iter_rows(values_only=False):
                    for cell in row:
                        val = cell.value
                        if val is None:
                            continue
                        text = str(val)
                        for p_idx, pattern in enumerate(patterns):
                            for match in pattern.finditer(text):
                                mid = match.group(1)
                                # Store cell coordinate without sheet name (e.g., "P1" instead of "Sheet1!P1")
                                cells_map[mid].add(cell.coordinate)
                                ids_per_pattern[p_idx].add(mid)
            # produce sorted list of ids preserving natural order
            ids = sorted(cells_map.keys())
            # Format cells as "Column P: Row (1,5,7)" grouped by column
            cells_str_map = {}
            for k, cell_coords in cells_map.items():
                # Group by column
                col_to_rows: dict[str, list[int]] = defaultdict(list)
                for coord in sorted(cell_coords):
                    # Parse coordinate like "P1" -> column "P", row 1
                    match = re.match(r"([A-Z]+)(\d+)", coord)
                    if match:
                        col = match.group(1)
                        row = int(match.group(2))
                        col_to_rows[col].append(row)
                # Format as "Column P: Row (1,5,7)"
                formatted_parts = []
                for col in sorted(col_to_rows.keys()):
                    rows = sorted(col_to_rows[col])
                    if len(rows) == 1:
                        formatted_parts.append(f"Column {col}: Row ({rows[0]})")
                    else:
                        formatted_parts.append(f"Column {col}: Row ({','.join(map(str, rows))})")
                cells_str_map[k] = "; ".join(formatted_parts)
            return ids, cells_str_map, ids_per_pattern
        except Exception:
            # fallback to text extraction
            text = _decode_bytes(raw)
            extracted_ids: set[str] = set()
            for p_idx, pattern in enumerate(patterns):
                found = _extract_ids_from_text(text, pattern)
                ids_per_pattern[p_idx].update(found)
                extracted_ids.update(found)
            ids = sorted(extracted_ids)
            return ids, {}, ids_per_pattern

    # Non-excel fallback
    text = _decode_bytes(raw)
    extracted_ids: set[str] = set()
    for p_idx, pattern in enumerate(patterns):
        found = _extract_ids_from_text(text, pattern)
        ids_per_pattern[p_idx].update(found)
        extracted_ids.update(found)
    ids = sorted(extracted_ids)
    return ids, {}, ids_per_pattern


def _build_pdf_report(
    work_product_filename: str,
    ids_in_work_product: list[str],
    missing_ids: list[str],
    work_product_cells: dict[str, str] | None = None,
) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 12, f"Traceability report for - {work_product_filename}", ln=1)

    pdf.set_font("Arial", "", 11)
    pdf.ln(4)
    pdf.cell(0, 8, f"Total IDs in work product: {len(ids_in_work_product)}", ln=1)
    pdf.cell(0, 8, f"Missing IDs: {len(missing_ids)}", ln=1)
    pdf.ln(4)

    if missing_ids:
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 8, "Missing IDs:", ln=1)
        pdf.set_font("Arial", "", 11)
        for mid in missing_ids:
            pdf.cell(0, 7, f"- {mid}", ln=1)
    else:
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 8, "All requirement IDs are present in input documents.", ln=1)

    # Add a simple table showing where each ID in the work product was found (cell address)
    if work_product_cells:
        pdf.ln(6)
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 8, "Work Product - ID locations", ln=1)
        pdf.set_font("Arial", "B", 10)
        # Header - adjust column widths for better display
        col1_w = 70
        col2_w = 120
        line_h = 7
        pdf.cell(col1_w, line_h, "Requirement ID", border=1, ln=0)
        pdf.cell(col2_w, line_h, "Cell(s)", border=1, ln=1)
        pdf.set_font("Arial", "", 9)
        for wid in ids_in_work_product:
            cells = work_product_cells.get(wid, "")
            
            # Truncate long IDs if needed
            display_id = wid[:28] + ("..." if len(wid) > 28 else "")
            # Truncate long cell strings if needed (but try to keep complete entries)
            display_cells = cells[:115] + ("..." if len(cells) > 115 else "")
            
            # Write row
            pdf.cell(col1_w, line_h, display_id, border=1, ln=0)
            pdf.cell(col2_w, line_h, display_cells, border=1, ln=1)

    return bytes(pdf.output(dest="S"))


@app.post("/traceability/check")
async def check_traceability(
    work_product: UploadFile = File(..., description="File containing requirement IDs to verify"),
    input_documents: List[UploadFile] = File(..., description="Documents expected to contain all IDs"),
    work_product_formats: str = Form(..., description="JSON list of format strings for work product or single string"),
    work_product_format_doc_map: str = Form(
        ...,
        description="JSON list mapping each work product format index to an input document index (0-based, aligned to input_documents).",
    ),
    work_product_sheet: Optional[str] = Form(None, description="Optional sheet name to read from the work product Excel file"),
    input_sheet_names: List[str] = Form([], description="Optional per-input sheet names (one per input document)"),
    download: bool = Query(False, description="Set to true to download PDF report"),
):
    """
    Accepts a work product file and one or more input documents, extracts requirement IDs
    matching the provided format(s), and identifies any IDs missing from the input documents.

    Set `download=true` to receive a PDF report; otherwise, returns JSON summary.
    """
    import json
    
    # Parse work_product_formats
    wp_formats: List[str] = []
    try:
        parsed = json.loads(work_product_formats)
        if isinstance(parsed, list):
            wp_formats = [str(p) for p in parsed]
        else:
            wp_formats = [str(parsed)]
    except (json.JSONDecodeError, TypeError):
        # Treat as single string
        wp_formats = [work_product_formats]
        
    # Compile patterns for work product
    wp_patterns = [_format_to_regex(f) for f in wp_formats if f]
    if not wp_patterns:
        # Fallback if empty, though ideally should error
        wp_patterns = [_format_to_regex("SG_$_TSR_$$")] 

    # Parse work_product_format_doc_map
    try:
        parsed_map = json.loads(work_product_format_doc_map)
        if not isinstance(parsed_map, list):
            raise ValueError("work_product_format_doc_map must be a JSON list")
        doc_map: list[int] = [int(x) for x in parsed_map]
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid work_product_format_doc_map. Expected JSON list of integers.")

    if len(doc_map) != len(wp_patterns):
        raise HTTPException(
            status_code=400,
            detail="work_product_format_doc_map length must match work_product_formats length.",
        )

    if not input_documents:
        raise HTTPException(status_code=400, detail="At least one input document is required.")

    for idx, d in enumerate(doc_map):
        if d < 0 or d >= len(input_documents):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid mapping for format index {idx}: input document index {d} is out of range.",
            )

    # Read work product once and capture both cell locations and IDs per pattern
    wp_name = (work_product.filename or "")
    wp_raw = await work_product.read()
    work_ids, work_product_cells, work_ids_per_pattern = _extract_ids_and_cells_from_work_product(
        wp_name, wp_raw, wp_patterns, sheet_name=work_product_sheet
    )

    # Build pattern indices by mapped input document index
    pattern_indices_by_doc: dict[int, list[int]] = defaultdict(list)
    for p_idx, mapped_doc_idx in enumerate(doc_map):
        pattern_indices_by_doc[mapped_doc_idx].append(p_idx)

    # IDs required in each input document are the IDs from the work product that match patterns mapped to that doc
    required_ids_by_doc: dict[int, set[str]] = defaultdict(set)
    for p_idx, mapped_doc_idx in enumerate(doc_map):
        required_ids_by_doc[mapped_doc_idx].update(work_ids_per_pattern[p_idx])

    # Extract IDs from each input document using only its mapped patterns
    found_ids_by_doc: dict[int, set[str]] = defaultdict(set)
    for i, doc in enumerate(input_documents):
        p_indices = pattern_indices_by_doc.get(i, [])
        if not p_indices:
            continue

        sheet_n = None
        if input_sheet_names and i < len(input_sheet_names):
            val = input_sheet_names[i]
            if val and val.strip():
                sheet_n = val.strip()

        doc_raw = await doc.read()
        doc_text = _read_uploaded_text_from_bytes(doc.filename or "", doc_raw, sheet_name=sheet_n)

        for p_idx in p_indices:
            found_ids_by_doc[i].update(_extract_ids_from_text(doc_text, wp_patterns[p_idx]))

    # Missing IDs are evaluated ONLY against their mapped input document(s)
    missing_ids_set: set[str] = set()
    missing_by_document: list[dict[str, object]] = []
    for doc_idx, required_ids in required_ids_by_doc.items():
        found = found_ids_by_doc.get(doc_idx, set())
        missing_for_doc = sorted([rid for rid in required_ids if rid not in found])
        missing_ids_set.update(missing_for_doc)
        missing_by_document.append(
            {
                "input_document_index": doc_idx,
                "input_document_name": input_documents[doc_idx].filename,
                "missing_ids": missing_for_doc,
                "missing_count": len(missing_for_doc),
            }
        )

    missing_ids = sorted(missing_ids_set)

    summary = {
        "work_product_formats": wp_formats,
        "total_work_product_ids": len(work_ids),
        "unique_work_product_ids": work_ids,
        "missing_ids": missing_ids,
        "missing_count": len(missing_ids),
        "work_product_cells": work_product_cells,
        "missing_by_document": sorted(missing_by_document, key=lambda x: int(x["input_document_index"])),
    }

    if download:
        pdf_bytes = _build_pdf_report(wp_name, work_ids, missing_ids, work_product_cells)
        headers = {
            "Content-Disposition": 'attachment; filename="traceability-report.pdf"',
        }
        return StreamingResponse(io.BytesIO(pdf_bytes), headers=headers, media_type="application/pdf")

    return summary
