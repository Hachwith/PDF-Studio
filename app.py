from __future__ import annotations

from io import BytesIO
import re
import zipfile

from flask import Flask, flash, redirect, render_template, request, send_file, url_for
from pypdf import PdfReader, PdfWriter


app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-before-production"
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024  # 32 MB


def parse_page_ranges(ranges_text: str, max_pages: int) -> list[tuple[int, int]]:
    """Parse user input like '1-2,3-5' into zero-based page index tuples."""
    cleaned = ranges_text.strip()
    if not cleaned:
        raise ValueError("Please provide at least one page range.")

    parts = [item.strip() for item in cleaned.split(",") if item.strip()]
    parsed: list[tuple[int, int]] = []

    for part in parts:
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if not match:
            raise ValueError(f"Invalid range '{part}'. Use format like 1-3,4-6.")

        start, end = int(match.group(1)), int(match.group(2))
        if start < 1 or end < 1 or start > end:
            raise ValueError(f"Invalid range '{part}'. Start must be <= end and >= 1.")
        if end > max_pages:
            raise ValueError(f"Range '{part}' exceeds total pages ({max_pages}).")

        parsed.append((start - 1, end - 1))

    return parsed


def parse_page_list(page_list_text: str, max_pages: int) -> set[int]:
    """Parse page list like '1,3,5' into zero-based page indexes."""
    cleaned = page_list_text.strip()
    if not cleaned:
        return set(range(max_pages))

    pages: set[int] = set()
    for token in [item.strip() for item in cleaned.split(",") if item.strip()]:
        if not token.isdigit():
            raise ValueError("Pages must be numbers separated by commas (example: 1,3,5).")
        page_num = int(token)
        if page_num < 1 or page_num > max_pages:
            raise ValueError(f"Page number {page_num} is out of bounds (1-{max_pages}).")
        pages.add(page_num - 1)

    return pages


@app.route("/", methods=["GET"])
def home():
    return render_template("index.html")


@app.route("/merge", methods=["POST"])
def merge_pdfs():
    files = request.files.getlist("pdf_files")
    valid_files = [file for file in files if file and file.filename.lower().endswith(".pdf")]

    if len(valid_files) < 2:
        flash("Upload at least two PDF files for merging.", "error")
        return redirect(url_for("home"))

    writer = PdfWriter()
    for uploaded in valid_files:
        reader = PdfReader(uploaded.stream)
        for page in reader.pages:
            writer.add_page(page)

    output = BytesIO()
    writer.write(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="merged.pdf",
        mimetype="application/pdf",
    )


@app.route("/split", methods=["POST"])
def split_pdf():
    uploaded = request.files.get("pdf_file")
    ranges = request.form.get("ranges", "")

    if not uploaded or not uploaded.filename.lower().endswith(".pdf"):
        flash("Upload one valid PDF file to split.", "error")
        return redirect(url_for("home"))

    reader = PdfReader(uploaded.stream)
    total_pages = len(reader.pages)

    try:
        page_ranges = parse_page_ranges(ranges, total_pages)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("home"))

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, (start, end) in enumerate(page_ranges, start=1):
            writer = PdfWriter()
            for page_index in range(start, end + 1):
                writer.add_page(reader.pages[page_index])

            part_buffer = BytesIO()
            writer.write(part_buffer)
            part_buffer.seek(0)
            archive.writestr(f"split_{index}_{start + 1}-{end + 1}.pdf", part_buffer.read())

    zip_buffer.seek(0)
    return send_file(
        zip_buffer,
        as_attachment=True,
        download_name="split_output.zip",
        mimetype="application/zip",
    )


@app.route("/rotate", methods=["POST"])
def rotate_pdf():
    uploaded = request.files.get("pdf_file")
    degrees = request.form.get("degrees", "90")
    pages_text = request.form.get("pages", "")

    if not uploaded or not uploaded.filename.lower().endswith(".pdf"):
        flash("Upload one valid PDF file to rotate.", "error")
        return redirect(url_for("home"))

    if degrees not in {"90", "180", "270"}:
        flash("Rotation must be 90, 180, or 270 degrees.", "error")
        return redirect(url_for("home"))

    reader = PdfReader(uploaded.stream)
    writer = PdfWriter()
    max_pages = len(reader.pages)

    try:
        selected_pages = parse_page_list(pages_text, max_pages)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("home"))

    rotate_by = int(degrees)
    for idx, page in enumerate(reader.pages):
        if idx in selected_pages:
            page.rotate(rotate_by)
        writer.add_page(page)

    output = BytesIO()
    writer.write(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="rotated.pdf",
        mimetype="application/pdf",
    )


@app.route("/extract-text", methods=["POST"])
def extract_text():
    uploaded = request.files.get("pdf_file")
    if not uploaded or not uploaded.filename.lower().endswith(".pdf"):
        flash("Upload one valid PDF file to extract text.", "error")
        return redirect(url_for("home"))

    reader = PdfReader(uploaded.stream)
    text_parts: list[str] = []

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        text_parts.append(f"--- Page {page_number} ---\n{page_text}\n")

    output = BytesIO("\n".join(text_parts).encode("utf-8"))
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="extracted_text.txt",
        mimetype="text/plain",
    )


if __name__ == "__main__":
    app.run(debug=True)
