"""
Email Parser Service
Extracts sender info, body text, and PDF attachments from email JSON.
"""

import httpx
from pathlib import Path
from typing import Optional
from pydantic import BaseModel


class EmailAttachment(BaseModel):
    filename: str
    download_url: Optional[str] = None
    part_id: str


class ParsedEmail(BaseModel):
    sender_name: str
    sender_email: str
    recipients: list[str]
    subject: str
    body_plain: Optional[str] = None
    body_html: Optional[str] = None
    attachments: list[EmailAttachment]


def parse_email(email_json: dict) -> ParsedEmail:
    """Extract all useful info from the email JSON."""
    
    result = {
        "sender_name": email_json["sender"]["name"],
        "sender_email": email_json["sender"]["email"],
        "recipients": email_json["recipients"],
        "subject": email_json["subject"],
        "body_plain": None,
        "body_html": None,
        "attachments": []
    }
    
    def extract_parts(parts: list):
        for part in parts:
            mime_type = part.get("mimeType", "")
            
            # Email body
            if mime_type == "text/plain" and part.get("content"):
                result["body_plain"] = part["content"]
            elif mime_type == "text/html" and part.get("content"):
                result["body_html"] = part["content"]
            
            # PDF attachments
            elif mime_type == "application/pdf":
                result["attachments"].append(EmailAttachment(
                    filename=part.get("filename", "attachment.pdf"),
                    download_url=part.get("attachmentLink"),
                    part_id=part.get("partId", "")
                ))
            
            # Recurse into nested parts
            if "parts" in part:
                extract_parts(part["parts"])
    
    if "payload" in email_json and "parts" in email_json["payload"]:
        extract_parts(email_json["payload"]["parts"])
    
    return ParsedEmail(**result)


async def download_pdf(url: str, save_path: Optional[Path] = None) -> bytes:
    """Download PDF from URL (e.g., Google Drive link)."""
    async with httpx.AsyncClient(follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
        
        pdf_bytes = response.content
        
        if save_path:
            save_path.parent.mkdir(parents=True, exist_ok=True)
            save_path.write_bytes(pdf_bytes)
        
        return pdf_bytes


def get_fillable_attachment(parsed_email: ParsedEmail) -> Optional[EmailAttachment]:
    """Get the attachment that has a download URL (the one to fill)."""
    for attachment in parsed_email.attachments:
        if attachment.download_url:
            return attachment
    return None

