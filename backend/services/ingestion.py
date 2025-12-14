"""
Ingestion Pipeline
Uses LLM to intelligently extract ALL personal information from Gmail.
"""

import json
from typing import Optional
from datetime import datetime
from openai import OpenAI

from backend.config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL
from backend.services.gmail_service import GmailService
from backend.services.knowledge_graph import (
    get_knowledge_graph, 
    UserProfile, 
    Contact, 
    Entity
)
from backend.services.entity_extractor import get_entity_extractor


# OpenRouter client for LLM calls
client = OpenAI(
    api_key=OPENROUTER_API_KEY,
    base_url=OPENROUTER_BASE_URL,
)


PERSONAL_INFO_PROMPT = """You are extracting FORM-FILLING data about the user ({user_email}) from their emails.

EMAILS:
{emails}

EXTRACT ONLY DATA USEFUL FOR FILLING OFFICIAL FORMS (DMV, tax, employment, insurance, medical, etc.):

PRIORITY DATA (most useful for forms):
1. LEGAL NAME - full name as it appears on official documents
2. HOME ADDRESS - complete with street, apt/unit, city, state, ZIP
3. PHONE - mobile and work numbers with area codes
4. DATE OF BIRTH - exact date
5. DRIVER'S LICENSE NUMBER
6. SSN LAST 4 DIGITS
7. EMPLOYER NAME & JOB TITLE
8. VEHICLE - make, model, year, license plate, VIN
9. EMERGENCY CONTACT - name and phone
10. INSURANCE - policy numbers, provider names
11. MEDICAL - doctor name, health insurance

DO NOT EXTRACT (useless for forms):
- Subscription IDs
- IP addresses
- Organization/API IDs
- Booking references
- Order numbers
- Random account IDs
- App-specific data

Return JSON:
{{
  "name": "full legal name",
  "phone": "primary phone (xxx) xxx-xxxx",
  "phone_work": "work phone",
  "address": "street address with apt/unit",
  "city": "city",
  "state": "2-letter state code",
  "zip_code": "ZIP code",
  "date_of_birth": "YYYY-MM-DD",
  "employer": "employer name",
  "job_title": "job title",
  "driver_license": "license number",
  "ssn_last4": "last 4 of SSN",
  "vehicle_make": "car make",
  "vehicle_model": "car model",
  "vehicle_year": "year",
  "license_plate": "plate number",
  "vin": "vehicle VIN",
  "emergency_contact_name": "emergency contact name",
  "emergency_contact_phone": "their phone",
  "health_insurance_provider": "insurance company",
  "health_insurance_id": "member ID",
  "auto_insurance_provider": "car insurance company",
  "auto_insurance_policy": "policy number",
  "doctor_name": "primary doctor",
  "pharmacy": "pharmacy name"
}}

Only include fields with ACTUAL data found. Omit empty fields."""


class IngestionPipeline:
    """Pipeline for ingesting user data into the knowledge graph."""
    
    def __init__(self, user_id: str):
        self.user_id = user_id
        self.gmail = GmailService(user_id)
        self.kg = get_knowledge_graph()
        self.extractor = get_entity_extractor()
        self.user_email = user_id
    
    async def run_full_ingestion(self, 
                                  max_emails: int = 1000,
                                  max_contacts: int = 200,
                                  months_back: int = 24) -> dict:
        """
        Run full ingestion pipeline with LLM-powered information extraction.
        """
        stats = {
            "user_created": False,
            "contacts_added": 0,
            "emails_processed": 0,
            "personal_info_extracted": 0,
            "entities_extracted": 0,
            "errors": [],
        }
        
        print(f"Starting ingestion for {self.user_id}")
        
        # 1. Get user profile from Gmail
        try:
            profile = self.gmail.get_user_profile()
            if profile.get("email"):
                self.kg.create_or_update_user(UserProfile(
                    email=profile["email"],
                    name=profile.get("name"),
                ))
                self.user_email = profile["email"]
                stats["user_created"] = True
                print(f"User profile created: {profile.get('name')}")
        except Exception as e:
            stats["errors"].append(f"Failed to get user profile: {e}")
            print(f"Error getting profile: {e}")
        
        # 2. Ingest contacts
        try:
            contacts = self.gmail.get_contacts(max_results=max_contacts)
            for contact_data in contacts:
                try:
                    if contact_data.get("email"):
                        contact = Contact(
                            email=contact_data.get("email", ""),
                            name=contact_data.get("name"),
                            company=contact_data.get("company"),
                            phone=contact_data.get("phone"),
                        )
                        self.kg.add_contact(self.user_email, contact)
                        stats["contacts_added"] += 1
                except Exception:
                    continue
            print(f"Added {stats['contacts_added']} contacts")
        except Exception as e:
            stats["errors"].append(f"Failed to ingest contacts: {e}")
            print(f"Error ingesting contacts: {e}")
        
        # 3. Get emails for analysis
        try:
            print(f"Fetching up to {max_emails} emails from last {months_back} months...")
            emails = self.gmail.get_emails(
                max_results=max_emails,
                months_back=months_back
            )
            print(f"Fetched {len(emails)} emails")
            
            # Process emails for entities
            for email in emails:
                try:
                    self._process_email_entities(email)
                    stats["emails_processed"] += 1
                except Exception as e:
                    continue
            
            # 4. Use LLM to extract personal information from emails
            print("Analyzing emails for personal information...")
            personal_info = await self._extract_personal_info_with_llm(emails)
            
            if personal_info:
                await self._update_user_with_extracted_info(personal_info)
                stats["personal_info_extracted"] = len([v for v in personal_info.values() if v])
                print(f"Extracted {stats['personal_info_extracted']} personal data points")
            
            stats["entities_extracted"] = self._count_entities()
            
        except Exception as e:
            stats["errors"].append(f"Failed to process emails: {e}")
            print(f"Error processing emails: {e}")
            import traceback
            traceback.print_exc()
        
        print(f"Ingestion complete: {stats}")
        return stats
    
    def _process_email_entities(self, email: dict) -> None:
        """Extract entities from email using NER."""
        email_id = email.get("id", "")
        subject = email.get("subject", "")
        body = email.get("body", "")[:2000]  # Limit for NER
        
        full_text = f"{subject}\n{body}"
        
        # Extract entities
        entities = self.extractor.extract_entities(full_text)
        for entity in entities:
            self.kg.add_entity(
                self.user_email,
                Entity(
                    name=entity.text,
                    entity_type=entity.label,
                    context=entity.context,
                    source_email_id=email_id
                )
            )
    
    async def _extract_personal_info_with_llm(self, emails: list) -> dict:
        """Use LLM to extract personal information from emails."""
        
        # Select most relevant emails for personal info extraction
        relevant_emails = self._select_relevant_emails(emails, max_count=50)
        
        if not relevant_emails:
            print("No relevant emails found!")
            return {}
        
        print(f"Selected {len(relevant_emails)} relevant emails for analysis")
        
        # Log what emails we're analyzing
        for i, e in enumerate(relevant_emails[:10]):
            print(f"  [{i+1}] {e.get('subject', 'No subject')[:60]}")
        
        # Format emails for LLM - include more detail
        email_text = "\n\n" + "="*50 + "\n\n".join([
            f"EMAIL #{i+1}\n"
            f"Subject: {e.get('subject', 'No subject')}\n"
            f"From: {e.get('sender_name', '')} <{e.get('sender_email', '')}>\n"
            f"To: {e.get('to', '')}\n"
            f"Date: {e.get('date', '')}\n"
            f"Content:\n{e.get('body', '') or e.get('snippet', '')}"
            for i, e in enumerate(relevant_emails)
        ])
        
        prompt = PERSONAL_INFO_PROMPT.format(
            user_email=self.user_email,
            emails=email_text[:50000]  # Limit total size
        )
        
        print(f"Sending {len(prompt)} chars to LLM for analysis...")
        
        try:
            response = client.chat.completions.create(
                model="google/gemini-2.5-flash",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=4000,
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
            print(f"LLM response received: {len(content)} chars")
            print(f"Raw response preview: {content[:500]}")
            
            # Parse JSON response
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]
            
            result = json.loads(content.strip())
            print(f"Extracted data: {json.dumps(result, indent=2)}")
            return result
            
        except Exception as e:
            print(f"LLM extraction failed: {e}")
            import traceback
            traceback.print_exc()
            return {}
    
    def _select_relevant_emails(self, emails: list, max_count: int = 50) -> list:
        """Select emails most likely to contain form-useful personal information."""
        
        # High-value keywords (official/government/financial)
        high_value = [
            'dmv', 'license', 'registration', 'renewal', 'insurance', 
            'tax', 'w2', '1099', 'irs', 'government', 'social security',
            'bank', 'statement', 'account', 'direct deposit', 'payroll',
            'employment', 'offer letter', 'onboarding', 'hr ',
            'medical', 'healthcare', 'doctor', 'prescription', 'pharmacy',
            'emergency contact', 'beneficiary'
        ]
        
        # Medium-value keywords (shipping/orders with address)
        medium_value = [
            'shipping', 'delivery', 'ship to', 'deliver to', 'your order',
            'confirmation', 'receipt', 'invoice', 'purchased',
            'appointment', 'scheduled', 'booking',
            'vehicle', 'car', 'auto ', 'vin',
            'birthday', 'date of birth', 'dob',
            'phone', 'contact', 'verify your'
        ]
        
        def relevance_score(email: dict) -> int:
            text = f"{email.get('subject', '')} {email.get('body', '')[:500]}".lower()
            score = 0
            score += sum(3 for kw in high_value if kw in text)
            score += sum(1 for kw in medium_value if kw in text)
            return score
        
        # Sort by relevance and take top N
        sorted_emails = sorted(emails, key=relevance_score, reverse=True)
        selected = sorted_emails[:max_count]
        
        # Log top selections
        print(f"Top email subjects by relevance:")
        for e in selected[:5]:
            print(f"  - {e.get('subject', 'No subject')[:50]}")
        
        return selected
    
    async def _update_user_with_extracted_info(self, info: dict) -> None:
        """Update user profile and properties with extracted information."""
        
        # Update user profile fields
        profile_fields = ['name', 'phone', 'address', 'city', 'state', 'zip_code', 'date_of_birth']
        profile_updates = {k: v for k, v in info.items() if k in profile_fields and v}
        
        if profile_updates:
            current_user = self.kg.get_user(self.user_email) or {}
            merged = {**current_user, **profile_updates, 'email': self.user_email}
            self.kg.create_or_update_user(UserProfile(**{
                k: v for k, v in merged.items() 
                if k in ['email', 'name', 'phone', 'address', 'city', 'state', 'zip_code', 'date_of_birth']
            }))
            print(f"Updated profile with: {list(profile_updates.keys())}")
        
        # Store other fields as custom properties (form-useful data only)
        property_fields = {
            'phone_work': 'Work Phone',
            'employer': 'Employer',
            'job_title': 'Job Title',
            'driver_license': 'Driver License',
            'ssn_last4': 'SSN Last 4',
            'vehicle_make': 'Vehicle Make',
            'vehicle_model': 'Vehicle Model',
            'vehicle_year': 'Vehicle Year',
            'license_plate': 'License Plate',
            'vin': 'VIN',
            'emergency_contact_name': 'Emergency Contact',
            'emergency_contact_phone': 'Emergency Phone',
            'health_insurance_provider': 'Health Insurance',
            'health_insurance_id': 'Health Insurance ID',
            'auto_insurance_provider': 'Auto Insurance',
            'auto_insurance_policy': 'Auto Policy Number',
            'doctor_name': 'Primary Doctor',
            'pharmacy': 'Pharmacy',
        }
        
        for field, display_name in property_fields.items():
            if info.get(field):
                self.kg.set_user_property(self.user_email, display_name, str(info[field]))
                print(f"Set property: {display_name} = {info[field]}")
    
    def _count_entities(self) -> int:
        """Count total entities for user."""
        summary = self.kg.get_user_knowledge_summary(self.user_email)
        return summary.get("entity_count", 0)


async def run_ingestion_for_user(user_id: str, 
                                  max_emails: int = 1000,
                                  months_back: int = 24) -> dict:
    """
    Convenience function to run full ingestion for a user.
    """
    pipeline = IngestionPipeline(user_id)
    return await pipeline.run_full_ingestion(
        max_emails=max_emails,
        months_back=months_back
    )
