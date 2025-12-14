"""
Ink by Interaction API
Intelligent PDF form auto-fill powered by your Gmail data and personal knowledge graph.
"""

import base64
import uuid
from contextlib import asynccontextmanager
from typing import Optional
from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, RedirectResponse
from pydantic import BaseModel

from backend.config import FRONTEND_URL, GOOGLE_CLIENT_ID
from backend.services.email_parser import parse_email, download_pdf, get_fillable_attachment
from backend.services.pdf_analyzer import analyze_pdf, FormField, AnalysisResult
from backend.services.pdf_filler import fill_pdf, FillRequest, FieldValue
from backend.services.google_auth import (
    get_authorization_url,
    exchange_code_for_tokens,
    save_user_tokens,
    get_valid_credentials,
    delete_user_tokens,
)
from backend.services.gmail_service import GmailService
from backend.services.knowledge_graph import (
    get_knowledge_graph,
    UserProfile,
)
from backend.services.ingestion import run_ingestion_for_user
from backend.services.background_sync import start_scheduler, stop_scheduler


# Store OAuth states and PDF cache in memory
oauth_states: dict[str, str] = {}
pdf_cache: dict[str, bytes] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    # Startup: Initialize knowledge graph schema
    try:
        kg = get_knowledge_graph()
        kg.init_schema()
        print("Knowledge graph schema initialized")
    except Exception as e:
        print(f"Warning: Could not initialize knowledge graph: {e}")
    
    # Start background scheduler (optional, can be disabled for dev)
    # start_scheduler(interval_minutes=5)
    
    yield
    
    # Shutdown
    stop_scheduler()
    try:
        kg = get_knowledge_graph()
        kg.close()
    except Exception:
        pass


app = FastAPI(
    title="Ink by Interaction",
    description="Intelligent PDF form auto-fill powered by your Gmail data and personal knowledge graph",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================== Models ====================

class AnalyzeRequest(BaseModel):
    email_json: dict


class AnalyzeResponse(BaseModel):
    fields: list[FormField]
    page_count: int
    page_width: float
    page_height: float
    email_subject: str
    sender_name: str
    sender_email: str
    pdf_id: str


class FillFieldValue(BaseModel):
    id: str
    value: str
    x: float
    y: float
    width: float
    height: float
    page: int
    field_type: str = "text"
    label_position: str = "below"


class FillPdfRequest(BaseModel):
    pdf_id: str
    fields: list[FillFieldValue]
    page_width: float
    page_height: float


class UserProfileUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    date_of_birth: Optional[str] = None


class UserPropertyUpdate(BaseModel):
    key: str
    value: str


# ==================== Health & Info ====================

@app.get("/")
async def root():
    return {
        "message": "Ink by Interaction API",
        "version": "2.0.0",
        "features": ["Gmail OAuth", "Knowledge Graph", "Form Auto-Fill"]
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}


# ==================== OAuth Routes ====================

@app.get("/api/auth/login")
async def login():
    """
    Start OAuth flow - returns URL to redirect user to Google.
    """
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=500,
            detail="Google OAuth not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
        )
    
    auth_url, state = get_authorization_url()
    
    # Store state for verification
    session_id = str(uuid.uuid4())
    oauth_states[session_id] = state
    
    return {
        "auth_url": auth_url,
        "session_id": session_id
    }


@app.get("/api/auth/callback")
async def oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    background_tasks: BackgroundTasks = None
):
    """
    OAuth callback - exchanges code for tokens and starts ingestion.
    """
    from urllib.parse import quote
    
    try:
        print("=== OAuth Callback Started ===")
        
        # Exchange code for tokens
        print("Exchanging code for tokens...")
        credentials = exchange_code_for_tokens(code, state)
        print("✓ Tokens obtained")
        
        # Get user email to use as user_id
        print("Getting user info...")
        from googleapiclient.discovery import build
        service = build('oauth2', 'v2', credentials=credentials)
        user_info = service.userinfo().get().execute()
        user_email = user_info.get('email', '')
        user_name = user_info.get('name', '')
        print(f"✓ User: {user_email} ({user_name})")
        
        if not user_email:
            raise HTTPException(status_code=400, detail="Could not get user email")
        
        # Save tokens
        print("Saving tokens...")
        save_user_tokens(user_email, credentials)
        print("✓ Tokens saved")
        
        # Create/update user in knowledge graph
        print("Creating user in knowledge graph...")
        try:
            kg = get_knowledge_graph()
            kg.create_or_update_user(UserProfile(
                email=user_email,
                name=user_name,
            ))
            print("✓ User created in knowledge graph")
        except Exception as kg_error:
            print(f"⚠ Knowledge graph error (continuing anyway): {kg_error}")
        
        # Start ingestion in background (skip for now to debug)
        # if background_tasks:
        #     background_tasks.add_task(run_ingestion_for_user, user_email)
        
        # Redirect to frontend with user info
        redirect_url = f"{FRONTEND_URL}?user={quote(user_email)}&name={quote(user_name)}&status=connected"
        print(f"✓ Redirecting to: {redirect_url}")
        print("=== OAuth Callback Complete ===")
        return RedirectResponse(url=redirect_url, status_code=302)
        
    except Exception as e:
        import traceback
        print(f"❌ OAuth callback error: {e}")
        traceback.print_exc()
        error_url = f"{FRONTEND_URL}?error={quote(str(e))}"
        return RedirectResponse(url=error_url, status_code=302)


@app.get("/api/auth/status")
async def auth_status(user_id: str = Query(...)):
    """Check if user is authenticated."""
    credentials = get_valid_credentials(user_id)
    if credentials:
        return {"authenticated": True, "user_id": user_id}
    return {"authenticated": False}


@app.post("/api/auth/logout")
async def logout(user_id: str = Query(...)):
    """Logout user - delete stored tokens."""
    deleted = delete_user_tokens(user_id)
    return {"logged_out": deleted}


# ==================== Profile Routes ====================

@app.get("/api/profile")
async def get_profile(user_id: str = Query(...)):
    """Get user profile from knowledge graph."""
    kg = get_knowledge_graph()
    user = kg.get_user(user_id)
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    properties = kg.get_user_properties(user_id)
    summary = kg.get_user_knowledge_summary(user_id)
    
    return {
        "profile": user,
        "properties": properties,
        "summary": {
            "contact_count": summary.get("contact_count", 0),
            "entity_count": summary.get("entity_count", 0),
            "email_count": summary.get("email_count", 0),
        }
    }


@app.put("/api/profile")
async def update_profile(user_id: str = Query(...), update: UserProfileUpdate = None):
    """Update user profile."""
    kg = get_knowledge_graph()
    
    # Get existing user
    existing = kg.get_user(user_id)
    if not existing:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Merge updates
    profile_data = {**existing}
    if update:
        for key, value in update.model_dump(exclude_none=True).items():
            profile_data[key] = value
    
    profile_data["email"] = user_id
    kg.create_or_update_user(UserProfile(**profile_data))
    
    return {"success": True}


@app.post("/api/profile/property")
async def set_property(user_id: str = Query(...), prop: UserPropertyUpdate = None):
    """Set a custom property for the user."""
    if not prop:
        raise HTTPException(status_code=400, detail="Property required")
    
    kg = get_knowledge_graph()
    kg.set_user_property(user_id, prop.key, prop.value)
    
    return {"success": True}


@app.get("/api/profile/properties")
async def get_properties(user_id: str = Query(...)):
    """Get all custom properties for user."""
    kg = get_knowledge_graph()
    properties = kg.get_user_properties(user_id)
    return {"properties": properties}


# ==================== Ingestion Routes ====================

@app.post("/api/ingest")
async def trigger_ingestion(
    user_id: str = Query(...),
    background_tasks: BackgroundTasks = None,
    max_emails: int = Query(500),
    months_back: int = Query(6)
):
    """Manually trigger data ingestion for a user."""
    credentials = get_valid_credentials(user_id)
    if not credentials:
        raise HTTPException(status_code=401, detail="User not authenticated")
    
    if background_tasks:
        background_tasks.add_task(
            run_ingestion_for_user,
            user_id,
            max_emails,
            months_back
        )
        return {"status": "started", "message": "Ingestion started in background"}
    
    # Run synchronously if no background tasks
    result = await run_ingestion_for_user(user_id, max_emails, months_back)
    return {"status": "completed", "result": result}


# ==================== Knowledge Graph Queries ====================

@app.get("/api/knowledge/contacts")
async def get_contacts(user_id: str = Query(...), limit: int = Query(100)):
    """Get user's contacts from knowledge graph."""
    kg = get_knowledge_graph()
    contacts = kg.get_user_contacts(user_id, limit=limit)
    return {"contacts": contacts}


@app.get("/api/knowledge/entities")
async def get_entities(
    user_id: str = Query(...),
    entity_type: str = Query(None)
):
    """Get extracted entities from knowledge graph."""
    kg = get_knowledge_graph()
    
    if entity_type:
        entities = kg.get_entities_by_type(user_id, entity_type)
    else:
        # Get all entity types
        entity_types = ["PERSON", "ORG", "GPE", "DATE", "MONEY"]
        entities = []
        for et in entity_types:
            entities.extend(kg.get_entities_by_type(user_id, et))
    
    return {"entities": entities}


@app.get("/api/knowledge/query")
async def query_for_field(
    user_id: str = Query(...),
    field_label: str = Query(...)
):
    """Query knowledge graph for a specific form field value."""
    kg = get_knowledge_graph()
    value = kg.query_for_form_field(user_id, field_label)
    
    return {
        "field_label": field_label,
        "value": value,
        "found": value is not None
    }


# ==================== PDF Analysis Routes ====================

@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze_email(request: AnalyzeRequest, user_id: str = Query(None)):
    """
    Analyze an email JSON to detect PDF form fields.
    If user_id provided, uses knowledge graph for auto-fill.
    """
    try:
        parsed_email = parse_email(request.email_json)
        
        attachment = get_fillable_attachment(parsed_email)
        if not attachment:
            raise HTTPException(
                status_code=400,
                detail="No downloadable PDF attachment found in email"
            )
        
        pdf_bytes = await download_pdf(attachment.download_url)
        
        pdf_id = f"pdf_{hash(pdf_bytes) % 100000000}"
        pdf_cache[pdf_id] = pdf_bytes
        
        email_context = {
            "sender_name": parsed_email.sender_name,
            "sender_email": parsed_email.sender_email,
            "subject": parsed_email.subject,
            "body": parsed_email.body_plain or ""
        }
        
        # Get user's full knowledge if authenticated
        user_knowledge = None
        if user_id:
            try:
                kg = get_knowledge_graph()
                user_knowledge = kg.get_all_user_knowledge(user_id)
                print(f"Loaded knowledge for {user_id}: {len(user_knowledge.get('custom_properties', {}))} properties")
            except Exception as e:
                print(f"Warning: Could not load user knowledge: {e}")
        
        # Analyze the PDF with full knowledge context
        analysis = analyze_pdf(pdf_bytes, email_context, user_knowledge)
        
        return AnalyzeResponse(
            fields=analysis.fields,
            page_count=analysis.page_count,
            page_width=analysis.page_width,
            page_height=analysis.page_height,
            email_subject=parsed_email.subject,
            sender_name=parsed_email.sender_name,
            sender_email=parsed_email.sender_email,
            pdf_id=pdf_id
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/fill")
async def fill_form(request: FillPdfRequest):
    """Fill a PDF with the provided field values."""
    try:
        if request.pdf_id not in pdf_cache:
            raise HTTPException(
                status_code=404,
                detail="PDF not found. Please analyze the email again."
            )
        
        pdf_bytes = pdf_cache[request.pdf_id]
        
        field_values = [
            FieldValue(
                id=f.id,
                value=f.value,
                x=f.x,
                y=f.y,
                width=f.width,
                height=f.height,
                page=f.page,
                field_type=f.field_type,
                label_position=f.label_position,
            )
            for f in request.fields
        ]
        
        fill_request = FillRequest(
            fields=field_values,
            page_width=request.page_width,
            page_height=request.page_height
        )
        
        filled_pdf = fill_pdf(pdf_bytes, fill_request)
        
        return Response(
            content=filled_pdf,
            media_type="application/pdf",
            headers={
                "Content-Disposition": "attachment; filename=filled_form.pdf"
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/preview")
async def preview_pdf(request: FillPdfRequest):
    """Preview the filled PDF as base64."""
    try:
        if request.pdf_id not in pdf_cache:
            raise HTTPException(
                status_code=404,
                detail="PDF not found. Please analyze the email again."
            )
        
        pdf_bytes = pdf_cache[request.pdf_id]
        
        field_values = [
            FieldValue(
                id=f.id,
                value=f.value,
                x=f.x,
                y=f.y,
                width=f.width,
                height=f.height,
                page=f.page,
                field_type=f.field_type,
                label_position=f.label_position,
            )
            for f in request.fields
        ]
        
        fill_request = FillRequest(
            fields=field_values,
            page_width=request.page_width,
            page_height=request.page_height
        )
        
        filled_pdf = fill_pdf(pdf_bytes, fill_request)
        
        return {
            "pdf_base64": base64.b64encode(filled_pdf).decode("utf-8")
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
