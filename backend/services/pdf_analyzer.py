"""
PDF Analyzer Service
Uses Gemini 2.5 Flash via OpenRouter to detect fillable fields in any PDF form.
"""

import base64
import json
import fitz  # PyMuPDF
from io import BytesIO
from typing import Optional
from pydantic import BaseModel
from openai import OpenAI
from langfuse import Langfuse

from backend.config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, LANGFUSE_SECRET_KEY, LANGFUSE_PUBLIC_KEY, LANGFUSE_HOST


# Initialize Langfuse for tracing
langfuse = Langfuse(
    secret_key=LANGFUSE_SECRET_KEY,
    public_key=LANGFUSE_PUBLIC_KEY,
    host=LANGFUSE_HOST
)

# OpenRouter client (OpenAI-compatible API)
client = OpenAI(
    api_key=OPENROUTER_API_KEY,
    base_url=OPENROUTER_BASE_URL,
)


class FormField(BaseModel):
    """A detected field in the form."""
    id: str
    label: str
    field_type: str  # text, date, checkbox, signature, currency
    x: float  # x coordinate (0-1 normalized)
    y: float  # y coordinate (0-1 normalized) 
    width: float  # width (0-1 normalized)
    height: float  # height (0-1 normalized)
    page: int  # 0-indexed page number
    label_position: Optional[str] = None  # "above", "below", "left", "right" - where label is relative to blank
    suggested_value: Optional[str] = None
    source: Optional[str] = None  # where the suggested value came from


class AnalysisResult(BaseModel):
    """Result of analyzing a PDF form."""
    fields: list[FormField]
    page_count: int
    page_width: float
    page_height: float


def pdf_to_images(pdf_bytes: bytes, dpi: int = 300) -> list[tuple[bytes, float, float]]:
    """Convert PDF pages to PNG images. Returns list of (image_bytes, width, height)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    
    for page in doc:
        # Render at specified DPI
        mat = fitz.Matrix(dpi / 72, dpi / 72)
        pix = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")
        images.append((img_bytes, page.rect.width, page.rect.height))
    
    doc.close()
    return images


def encode_image_base64(image_bytes: bytes) -> str:
    """Encode image bytes to base64 string."""
    return base64.b64encode(image_bytes).decode("utf-8")


ANALYSIS_PROMPT = """Analyze this form and find each BLANK FIELD where text should be entered.

For EACH blank field (underline, box, line), return a JSON object:
- "id": unique identifier (e.g. "vin", "buyer_name", "seller_city")
- "label": what should go there (e.g. "IDENTIFICATION NUMBER", "PRINT NAME")
- "label_position": where is the label? "above" or "below" or "left" or "right"
- "field_type": "text" or "date" or "checkbox" or "signature" or "currency"
- "x": LEFT edge of the blank as decimal 0.0-1.0 (NOT the label, the BLANK LINE)
- "y": TOP edge of the blank as decimal 0.0-1.0 (where text baseline should go)
- "width": width of blank as decimal
- "height": height as decimal (usually 0.02-0.03 for a line)

CRITICAL RULES:
1. x,y MUST point to where TEXT SHOULD APPEAR - the blank line/box, NOT the label
2. If "PRINT NAME" is below an underline, y = top of underline (where you write)
3. Be PRECISE - a typical underline is 10-20pt tall (0.01-0.03 normalized)
4. Group related fields: seller_name, seller_address should be separate entries

Return ONLY valid JSON array, no other text."""


def analyze_page_with_vision(
    image_bytes: bytes,
    page_num: int,
    email_context: Optional[dict] = None,
    trace_id: Optional[str] = None
) -> list[FormField]:
    """Use Gemini 2.5 Flash to detect fields in a single page."""
    
    base64_image = encode_image_base64(image_bytes)
    
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": ANALYSIS_PROMPT},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{base64_image}",
                        "detail": "high"  # High detail for better accuracy
                    }
                }
            ]
        }
    ]
    
    # Use Gemini 2.5 Flash via OpenRouter
    response = client.chat.completions.create(
        model="google/gemini-2.5-flash",
        messages=messages,
        max_tokens=16384,
        temperature=0,
        extra_headers={
            "HTTP-Referer": "https://github.com/krish1905/ink",
            "X-Title": "Ink by Interaction",
        },
        extra_body={
            "provider": {
                "order": ["google-vertex/global"]
            }
        }
    )
    
    content = response.choices[0].message.content
    
    # Parse JSON response
    try:
        # Handle potential markdown code blocks
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]
        
        # Clean up the content - remove any trailing incomplete JSON
        content = content.strip()
        
        fields_data = json.loads(content)
    except json.JSONDecodeError as e:
        # Try to salvage partial JSON by finding complete objects
        print(f"JSON parse error: {e}")
        print(f"Response preview: {content[:500]}...")
        
        # Attempt to parse what we have by closing the array
        try:
            # Find the last complete object
            last_brace = content.rfind('}')
            if last_brace > 0:
                truncated = content[:last_brace+1] + ']'
                fields_data = json.loads(truncated)
                print(f"Recovered {len(fields_data)} fields from truncated response")
            else:
                return []
        except:
            return []
    
    # Convert to FormField objects
    fields = []
    for field_data in fields_data:
        field = FormField(
            id=f"p{page_num}_{field_data['id']}",
            label=field_data["label"],
            field_type=field_data.get("field_type", "text"),
            x=field_data["x"],
            y=field_data["y"],
            width=field_data.get("width", 0.2),
            height=field_data.get("height", 0.03),
            page=page_num
        )
        fields.append(field)
    
    return fields


def suggest_values_with_full_knowledge(
    fields: list[FormField],
    email_context: dict,
    user_knowledge: Optional[dict] = None
) -> list[FormField]:
    """
    Use LLM to intelligently match form fields with ALL available knowledge:
    - Email context (sender, subject, body)
    - User profile (name, address, phone, etc.)
    - Custom properties (driver license, SSN, etc.)
    - Contacts (people the user knows)
    - Entities extracted from emails
    """
    
    if not fields:
        return fields
    
    # Build context for the LLM
    field_list = [{"id": f.id, "label": f.label, "type": f.field_type} for f in fields]
    
    # Build comprehensive knowledge context
    knowledge_parts = []
    
    # Email context
    if email_context:
        knowledge_parts.append(f"""EMAIL CONTEXT:
- From: {email_context.get('sender_name', 'Unknown')} <{email_context.get('sender_email', 'Unknown')}>
- Subject: {email_context.get('subject', '')}
- Body: {email_context.get('body', '')[:500]}""")
    
    # User profile and knowledge
    if user_knowledge:
        profile = user_knowledge.get("profile", {})
        profile_str = "\n".join([f"  - {k}: {v}" for k, v in profile.items() if v])
        if profile_str:
            knowledge_parts.append(f"""USER PROFILE (the person filling this form):
{profile_str}""")
        
        # Custom properties
        props = user_knowledge.get("custom_properties", {})
        if props:
            props_str = "\n".join([f"  - {k}: {v}" for k, v in props.items()])
            knowledge_parts.append(f"""ADDITIONAL USER DATA:
{props_str}""")
        
        # Contacts
        contacts = user_knowledge.get("contacts", [])
        if contacts:
            contacts_str = "\n".join([f"  - {c.get('name', 'Unknown')} ({c.get('email', '')})" for c in contacts[:5]])
            knowledge_parts.append(f"""USER'S CONTACTS:
{contacts_str}""")
        
        # Entities from emails
        entities = user_knowledge.get("entities", {})
        if entities:
            for etype, elist in entities.items():
                if elist:
                    ent_str = ", ".join([e.get("name", "") for e in elist[:5]])
                    knowledge_parts.append(f"KNOWN {etype}s: {ent_str}")
    
    knowledge_context = "\n\n".join(knowledge_parts) if knowledge_parts else "No additional context available."
    
    prompt = f"""You are an intelligent form-filling assistant. Given the form fields and all available knowledge about the user, suggest values to auto-fill.

{knowledge_context}

FORM FIELDS TO FILL:
{json.dumps(field_list, indent=2)}

INSTRUCTIONS:
1. Match each field with the most relevant piece of knowledge
2. For name fields: Use the USER PROFILE name (not email sender) for buyer/applicant fields
3. For address fields: Use USER PROFILE address, city, state, zip
4. For date fields: Use date_of_birth if it's a DOB field
5. For any field matching a custom property key, use that property value
6. Only fill fields where you have ACTUAL data - never guess or make up values
7. If a field asks for seller/other party info, leave it empty (we only know buyer info)

Return a JSON object mapping field_id to the suggested value.
Only include fields you can confidently fill.
Return empty {{}} if nothing can be filled.

Return ONLY valid JSON: {{"field_id": "value", ...}}"""

    try:
        response = client.chat.completions.create(
            model="google/gemini-2.5-flash",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=2000,
            temperature=0,
            extra_headers={
                "HTTP-Referer": "https://github.com/krish1905/ink",
                "X-Title": "Ink by Interaction",
            },
            extra_body={
                "provider": {
                    "order": ["google-vertex/global"]
                }
            }
        )
        
        content = response.choices[0].message.content
        
        # Parse response
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]
        
        suggestions = json.loads(content.strip())
        
        # Apply suggestions to fields
        filled_count = 0
        for field in fields:
            if field.id in suggestions and suggestions[field.id]:
                field.suggested_value = suggestions[field.id]
                field.source = "knowledge_graph"
                filled_count += 1
        
        print(f"Auto-filled {filled_count}/{len(fields)} fields using knowledge graph")
                
    except Exception as e:
        print(f"Knowledge-based auto-fill failed: {e}")
        import traceback
        traceback.print_exc()
    
    return fields


def analyze_pdf(
    pdf_bytes: bytes,
    email_context: Optional[dict] = None,
    user_knowledge: Optional[dict] = None
) -> AnalysisResult:
    """Analyze a PDF form and detect all fillable fields."""
    
    # Convert PDF to images
    page_images = pdf_to_images(pdf_bytes)
    
    if not page_images:
        return AnalysisResult(fields=[], page_count=0, page_width=0, page_height=0)
    
    # Get page dimensions from first page
    _, page_width, page_height = page_images[0]
    
    # Analyze each page
    all_fields = []
    for page_num, (img_bytes, _, _) in enumerate(page_images):
        page_fields = analyze_page_with_vision(img_bytes, page_num, email_context)
        all_fields.extend(page_fields)
    
    # Use LLM to intelligently fill fields with ALL available knowledge
    all_fields = suggest_values_with_full_knowledge(all_fields, email_context, user_knowledge)
    
    # Log summary
    print(f"Analyzed {len(page_images)} pages, detected {len(all_fields)} fields")
    
    return AnalysisResult(
        fields=all_fields,
        page_count=len(page_images),
        page_width=page_width,
        page_height=page_height
    )

