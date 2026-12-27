import io
import os
import re
import statistics
from datetime import datetime

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_PDF_PAGES = 20
MIME_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class DocumentExtractionError(ValueError):
    pass


class DocumentValidationError(DocumentExtractionError):
    pass


def _ocr_image(image):
    try:
        import pytesseract
        from pytesseract import Output
        from pytesseract.pytesseract import (
            TesseractError,
            TesseractNotFoundError,
        )
    except ImportError as error:
        raise DocumentExtractionError(
            "OCR support is not installed. Install the project requirements "
            "and try again."
        ) from error

    command = current_app.config.get("TESSERACT_CMD") or os.getenv("TESSERACT_CMD")
    if command:
        pytesseract.pytesseract.tesseract_cmd = command
    prepared = ImageOps.grayscale(image)
    try:
        data = pytesseract.image_to_data(
            prepared,
            output_type=Output.DICT,
            config="--psm 6",
            timeout=15,
        )
    except TesseractNotFoundError as error:
        raise DocumentExtractionError(
            "Tesseract OCR was not found. Install Tesseract and set "
            "TESSERACT_CMD to the full path of tesseract.exe."
        ) from error
    except (TesseractError, RuntimeError) as error:
        raise DocumentExtractionError(
            "Tesseract OCR could not process this document. Check the "
            "installation and try again."
        ) from error
    finally:
        prepared.close()

    lines = {}
    confidences = []
    for text, raw_confidence, block, paragraph, line in zip(
        data["text"],
        data["conf"],
        data["block_num"],
        data["par_num"],
        data["line_num"],
    ):
        text = text.strip()
        try:
            confidence = float(raw_confidence)
        except (TypeError, ValueError):
            continue
        if text and confidence >= 0:
            lines.setdefault((block, paragraph, line), []).append(text)
            confidences.append(confidence)
    mean_confidence = (
        statistics.fmean(confidences) if confidences else 0.0
    )
    text_lines = [" ".join(words) for words in lines.values()]
    return "\n".join(text_lines), mean_confidence


def _extract_image(payload):
    try:
        with Image.open(io.BytesIO(payload)) as image:
            image_format = (image.format or "").upper()
            if image_format not in {"PNG", "JPEG"}:
                raise DocumentValidationError(
                    "Upload a valid PDF, PNG, JPG, or JPEG document."
                )
            image.load()
            text, confidence = _ocr_image(image)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise DocumentValidationError(
            "The image could not be read. Upload a valid PNG or JPEG file."
        ) from error
    return {
        "text": text,
        "confidence": confidence,
        "engine": "Tesseract",
    }


def _extract_pdf(payload):
    try:
        import pymupdf as fitz
    except ImportError as error:
        raise DocumentExtractionError(
            "PDF support is not installed."
        ) from error

    document = None
    try:
        document = fitz.open(stream=payload, filetype="pdf")
        if document.is_encrypted:
            raise DocumentValidationError(
                "Password-protected PDF files are not supported."
            )
        if document.page_count > MAX_PDF_PAGES:
            raise DocumentValidationError(
                f"PDF files may contain at most {MAX_PDF_PAGES} pages."
            )

        page_text = []
        confidences = []
        used_ocr = False
        for page in document:
            text = page.get_text("text").strip()
            if text:
                page_text.append(text)
                confidences.append(100.0)
                continue
            if page.rect.width > 2500 or page.rect.height > 2500:
                raise DocumentValidationError(
                    "The scanned PDF page is too large to process safely."
                )
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            with Image.open(io.BytesIO(pixmap.tobytes("png"))) as image:
                text, confidence = _ocr_image(image)
            used_ocr = True
            page_text.append(text)
            confidences.append(confidence)
    except DocumentExtractionError:
        raise
    except (fitz.FileDataError, RuntimeError, OSError) as error:
        raise DocumentValidationError(
            "The PDF could not be read. Upload a valid, unencrypted PDF."
        ) from error
    finally:
        if document is not None:
            document.close()
    return {
        "text": "\n".join(page_text),
        "confidence": (
            statistics.fmean(confidences) if confidences else 0.0
        ),
        "engine": "PyMuPDF and Tesseract" if used_ocr else "PyMuPDF text",
    }


def extract_document(payload, filename, content_type=None):
    if not payload:
        raise DocumentValidationError("The uploaded file is empty.")
    if len(payload) > MAX_DOCUMENT_BYTES:
        raise DocumentValidationError("Files must be 5 MB or smaller.")

    extension = os.path.splitext(filename or "")[1].casefold()
    expected_mime_type = MIME_TYPES.get(extension)
    if expected_mime_type is None:
        raise DocumentValidationError(
            "Upload a PDF, PNG, JPG, or JPEG document."
        )
    if content_type is not None:
        supplied_mime_type = content_type.split(";", 1)[0].strip().casefold()
        if supplied_mime_type != expected_mime_type:
            raise DocumentValidationError(
                "The uploaded file type does not match its extension."
            )

    if extension == ".pdf":
        if not payload.startswith(b"%PDF-"):
            raise DocumentValidationError("The uploaded PDF file is invalid.")
        return _extract_pdf(payload)

    if extension == ".png" and not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise DocumentValidationError("The uploaded PNG file is invalid.")
    if extension in {".jpg", ".jpeg"} and not payload.startswith(b"\xff\xd8"):
        raise DocumentValidationError("The uploaded JPEG file is invalid.")
    return _extract_image(payload)


def extract_certificate_fields(text):
    certificate_match = re.search(
        r"\bCERT\s*[-:]?\s*(\d{4})\s*[- ]\s*(\d{1,12})\b",
        text,
        re.IGNORECASE,
    )
    student_id_match = re.search(
        r"student\s*id\s*[:#-]?\s*(\d+)\b",
        text,
        re.IGNORECASE,
    )
    roll_match = re.search(
        r"(?:roll|register)(?:\s*(?:no|number))?\s*[:#-]?\s*"
        r"([A-Z0-9][A-Z0-9/-]{3,31})",
        text,
        re.IGNORECASE,
    )
    name_match = re.search(
        r"(?:student\s*)?name\s*[:#-]\s*([^\r\n]+)",
        text,
        re.IGNORECASE,
    )
    marks_match = re.search(
        r"(?:marks(?:\s*(?:obtained|scored))?|result)\s*[:#-]?\s*"
        r"(\d{1,3})\b",
        text,
        re.IGNORECASE,
    )
    subject_match = re.search(
        r"(?:subject|record\s*type)\s*[:#-]\s*([^\r\n]+)",
        text,
        re.IGNORECASE,
    )
    issue_date_match = re.search(
        r"(?:issue\s*date|date\s*of\s*issue)\s*[:#-]?\s*"
        r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})",
        text,
        re.IGNORECASE,
    )

    certificate_no = None
    if certificate_match:
        certificate_no = (
            f"CERT-{certificate_match.group(1)}-"
            f"{certificate_match.group(2).zfill(6)}"
        )
    name = name_match.group(1).strip(" \t:-") if name_match else None
    if name:
        name = re.sub(r"\s+", " ", name)[:120]
    marks = int(marks_match.group(1)) if marks_match else None
    issue_date = None
    if issue_date_match:
        raw_date = issue_date_match.group(1)
        date_formats = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")
        for date_format in date_formats:
            try:
                issue_date = datetime.strptime(raw_date, date_format).date().isoformat()
                break
            except ValueError:
                continue
    subject = (
        re.sub(r"\s+", " ", subject_match.group(1).strip())[:100]
        if subject_match
        else None
    )
    return {
        "certificate_no": certificate_no,
        "student_id": (
            int(student_id_match.group(1)) if student_id_match else None
        ),
        "name": name or None,
        "roll_no": roll_match.group(1).strip() if roll_match else None,
        "subject": subject,
        "marks": marks,
        "issue_date": issue_date,
    }
