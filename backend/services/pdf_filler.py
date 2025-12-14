"""
PDF Filler Service
Overlays text onto PDF at specified coordinates.
"""

import fitz  # PyMuPDF
from io import BytesIO
from typing import Optional
from pydantic import BaseModel


class FieldValue(BaseModel):
    """A field value to fill in the PDF."""
    id: str
    value: str
    x: float
    y: float
    width: float
    height: float
    page: int
    field_type: str = "text"
    label_position: str = "below"  # where label is: "above", "below", "left", "right"


class FillRequest(BaseModel):
    """Request to fill a PDF with values."""
    fields: list[FieldValue]
    page_width: float
    page_height: float


def fill_pdf(pdf_bytes: bytes, fill_request: FillRequest) -> bytes:
    """
    Fill a PDF by overlaying text at specified coordinates.
    Coordinates are normalized (0-1) and scaled to PDF dimensions.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    
    for field in fill_request.fields:
        if not field.value or field.value.strip() == "":
            continue
            
        if field.page >= len(doc):
            continue
        page = doc[field.page]
        
        # Get page dimensions and convert normalized coords to PDF points
        page_rect = page.rect
        x = field.x * page_rect.width
        y = field.y * page_rect.height
        width = field.width * page_rect.width
        height = field.height * page_rect.height
        
        # Use small fixed font size that fits form fields
        font_size = 8
        
        # Position text at the START of the detected field area
        # x stays the same, y needs small offset since PDF text is baseline-positioned
        text_x = x + 1  # tiny offset from left edge
        text_y = y + 8  # baseline offset (font is 8pt, so baseline ~8pts down)
        
        # For fields where label is ABOVE the blank, the y coord IS the blank
        # For fields where label is BELOW, we might need to adjust up slightly
        if field.label_position == "below":
            # The detected area includes space above label - position text higher
            text_y = y + 6
        
        text_point = fitz.Point(text_x, text_y)
        
        # Choose font style based on field type
        if field.field_type == "checkbox":
            if field.value.lower() in ["true", "yes", "x", "checked", "1"]:
                page.insert_text(text_point, "X", fontsize=font_size, fontname="helv", color=(0, 0, 0))
        elif field.field_type == "signature":
            page.insert_text(text_point, field.value, fontsize=font_size, fontname="helv-oblique", color=(0, 0, 0.5))
        else:
            # Don't truncate aggressively - let it flow
            page.insert_text(text_point, field.value, fontsize=font_size, fontname="helv", color=(0, 0, 0))
    
    # Save to bytes
    output = BytesIO()
    doc.save(output)
    doc.close()
    
    return output.getvalue()


def get_pdf_info(pdf_bytes: bytes) -> dict:
    """Get basic info about a PDF."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    info = {
        "page_count": len(doc),
        "pages": []
    }
    
    for i, page in enumerate(doc):
        info["pages"].append({
            "page": i,
            "width": page.rect.width,
            "height": page.rect.height
        })
    
    doc.close()
    return info

