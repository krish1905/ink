"""
Gmail Service
Fetches emails and contacts from Google APIs.
"""

import base64
import re
from typing import Optional
from datetime import datetime, timedelta
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials

from backend.services.google_auth import get_valid_credentials


class GmailService:
    """Service for interacting with Gmail and People APIs."""
    
    def __init__(self, user_id: str):
        self.user_id = user_id
        self._gmail_service = None
        self._people_service = None
        self._credentials: Optional[Credentials] = None
    
    @property
    def credentials(self) -> Optional[Credentials]:
        if self._credentials is None:
            self._credentials = get_valid_credentials(self.user_id)
        return self._credentials
    
    @property
    def gmail(self):
        """Get Gmail API service."""
        if self._gmail_service is None and self.credentials:
            self._gmail_service = build('gmail', 'v1', credentials=self.credentials)
        return self._gmail_service
    
    @property
    def people(self):
        """Get People API service."""
        if self._people_service is None and self.credentials:
            self._people_service = build('people', 'v1', credentials=self.credentials)
        return self._people_service
    
    def get_user_profile(self) -> dict:
        """Get the authenticated user's profile."""
        if not self.gmail:
            return {}
        
        profile = self.gmail.users().getProfile(userId='me').execute()
        return {
            "email": profile.get("emailAddress"),
            "messages_total": profile.get("messagesTotal"),
            "threads_total": profile.get("threadsTotal"),
        }
    
    def get_contacts(self, max_results: int = 500) -> list[dict]:
        """Get user's contacts from People API."""
        if not self.people:
            return []
        
        contacts = []
        page_token = None
        
        while len(contacts) < max_results:
            result = self.people.people().connections().list(
                resourceName='people/me',
                pageSize=min(100, max_results - len(contacts)),
                personFields='names,emailAddresses,organizations,phoneNumbers',
                pageToken=page_token
            ).execute()
            
            connections = result.get('connections', [])
            for person in connections:
                contact = self._parse_contact(person)
                if contact.get("email"):
                    contacts.append(contact)
            
            page_token = result.get('nextPageToken')
            if not page_token:
                break
        
        return contacts
    
    def _parse_contact(self, person: dict) -> dict:
        """Parse a person resource into a contact dict."""
        contact = {}
        
        # Get primary name
        names = person.get('names', [])
        if names:
            contact['name'] = names[0].get('displayName', '')
        
        # Get primary email
        emails = person.get('emailAddresses', [])
        if emails:
            contact['email'] = emails[0].get('value', '')
        
        # Get primary organization
        orgs = person.get('organizations', [])
        if orgs:
            contact['company'] = orgs[0].get('name', '')
            contact['title'] = orgs[0].get('title', '')
        
        # Get primary phone
        phones = person.get('phoneNumbers', [])
        if phones:
            contact['phone'] = phones[0].get('value', '')
        
        return contact
    
    def get_emails(self, max_results: int = 500, 
                   months_back: int = 6) -> list[dict]:
        """Get user's emails from Gmail."""
        if not self.gmail:
            return []
        
        # Calculate date filter
        after_date = datetime.now() - timedelta(days=months_back * 30)
        query = f"after:{after_date.strftime('%Y/%m/%d')}"
        
        emails = []
        page_token = None
        
        while len(emails) < max_results:
            result = self.gmail.users().messages().list(
                userId='me',
                q=query,
                maxResults=min(100, max_results - len(emails)),
                pageToken=page_token
            ).execute()
            
            messages = result.get('messages', [])
            
            for msg_ref in messages:
                try:
                    email = self._get_email_details(msg_ref['id'])
                    if email:
                        emails.append(email)
                except Exception as e:
                    print(f"Error fetching email {msg_ref['id']}: {e}")
                    continue
            
            page_token = result.get('nextPageToken')
            if not page_token:
                break
        
        return emails
    
    def _get_email_details(self, message_id: str) -> Optional[dict]:
        """Get full email details."""
        msg = self.gmail.users().messages().get(
            userId='me',
            id=message_id,
            format='full'
        ).execute()
        
        headers = {h['name'].lower(): h['value'] for h in msg.get('payload', {}).get('headers', [])}
        
        # Parse sender
        sender = headers.get('from', '')
        sender_email = self._extract_email(sender)
        sender_name = self._extract_name(sender)
        
        # Get body
        body = self._get_body(msg.get('payload', {}))
        
        return {
            "id": message_id,
            "thread_id": msg.get('threadId'),
            "subject": headers.get('subject', ''),
            "sender": sender,
            "sender_email": sender_email,
            "sender_name": sender_name,
            "to": headers.get('to', ''),
            "date": headers.get('date', ''),
            "snippet": msg.get('snippet', ''),
            "body": body[:5000] if body else '',  # Limit body size
            "labels": msg.get('labelIds', []),
        }
    
    def _get_body(self, payload: dict) -> str:
        """Extract email body from payload."""
        body = ""
        
        if 'body' in payload and payload['body'].get('data'):
            body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8', errors='ignore')
        
        if 'parts' in payload:
            for part in payload['parts']:
                if part.get('mimeType') == 'text/plain':
                    if part.get('body', {}).get('data'):
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')
                        break
                elif 'parts' in part:
                    # Nested multipart
                    body = self._get_body(part)
                    if body:
                        break
        
        # Clean up the body
        body = self._clean_body(body)
        return body
    
    def _clean_body(self, body: str) -> str:
        """Clean email body text."""
        # Remove HTML tags if present
        body = re.sub(r'<[^>]+>', ' ', body)
        # Remove excessive whitespace
        body = re.sub(r'\s+', ' ', body)
        # Remove URLs
        body = re.sub(r'https?://\S+', '', body)
        return body.strip()
    
    def _extract_email(self, sender: str) -> str:
        """Extract email address from sender string."""
        match = re.search(r'<([^>]+)>', sender)
        if match:
            return match.group(1)
        # Maybe just an email address
        if '@' in sender:
            return sender.strip()
        return ''
    
    def _extract_name(self, sender: str) -> str:
        """Extract name from sender string."""
        # "John Doe <john@example.com>" -> "John Doe"
        match = re.search(r'^([^<]+)<', sender)
        if match:
            return match.group(1).strip().strip('"\'')
        return ''
    
    def get_emails_since(self, since_timestamp: str, max_results: int = 100) -> list[dict]:
        """Get emails since a specific timestamp (for incremental sync)."""
        if not self.gmail:
            return []
        
        query = f"after:{since_timestamp}"
        
        result = self.gmail.users().messages().list(
            userId='me',
            q=query,
            maxResults=max_results
        ).execute()
        
        emails = []
        for msg_ref in result.get('messages', []):
            try:
                email = self._get_email_details(msg_ref['id'])
                if email:
                    emails.append(email)
            except Exception:
                continue
        
        return emails

