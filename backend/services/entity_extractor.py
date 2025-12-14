"""
Entity Extractor Service
Uses spaCy for Named Entity Recognition on email content.
"""

import re
from typing import Optional
from pydantic import BaseModel

# Lazy load spaCy to avoid slow startup
_nlp = None


def get_nlp():
    """Get spaCy NLP model (lazy loaded)."""
    global _nlp
    if _nlp is None:
        import spacy
        try:
            _nlp = spacy.load("en_core_web_lg")
        except OSError:
            # Fall back to smaller model if large not available
            try:
                _nlp = spacy.load("en_core_web_sm")
            except OSError:
                # Download the model
                import subprocess
                subprocess.run(["python", "-m", "spacy", "download", "en_core_web_sm"])
                _nlp = spacy.load("en_core_web_sm")
    return _nlp


class ExtractedEntity(BaseModel):
    """An entity extracted from text."""
    text: str
    label: str  # PERSON, ORG, GPE, DATE, MONEY, etc.
    start: int
    end: int
    context: Optional[str] = None


class EntityExtractor:
    """Extract named entities from text using spaCy."""
    
    # Entity types we care about for form filling
    RELEVANT_LABELS = {
        "PERSON",      # People's names
        "ORG",         # Organizations/companies
        "GPE",         # Geopolitical entities (cities, states, countries)
        "LOC",         # Locations
        "DATE",        # Dates
        "TIME",        # Times
        "MONEY",       # Monetary values
        "CARDINAL",    # Numbers
        "ORDINAL",     # Ordinal numbers
        "PHONE",       # Phone numbers (custom)
        "EMAIL",       # Email addresses (custom)
        "ADDRESS",     # Addresses (custom)
    }
    
    def __init__(self):
        self.nlp = get_nlp()
    
    def extract_entities(self, text: str, include_context: bool = True) -> list[ExtractedEntity]:
        """
        Extract named entities from text.
        
        Args:
            text: The text to analyze
            include_context: Whether to include surrounding context for each entity
            
        Returns:
            List of extracted entities
        """
        if not text or not text.strip():
            return []
        
        # Pre-process: extract patterns spaCy might miss
        custom_entities = self._extract_custom_patterns(text)
        
        # Run spaCy NER
        doc = self.nlp(text[:10000])  # Limit text length for performance
        
        entities = []
        
        for ent in doc.ents:
            if ent.label_ in self.RELEVANT_LABELS:
                context = None
                if include_context:
                    # Get surrounding sentence as context
                    context = self._get_context(text, ent.start_char, ent.end_char)
                
                entities.append(ExtractedEntity(
                    text=ent.text.strip(),
                    label=ent.label_,
                    start=ent.start_char,
                    end=ent.end_char,
                    context=context
                ))
        
        # Add custom pattern matches
        entities.extend(custom_entities)
        
        # Deduplicate
        entities = self._deduplicate(entities)
        
        return entities
    
    def _extract_custom_patterns(self, text: str) -> list[ExtractedEntity]:
        """Extract entities using regex patterns for things spaCy might miss."""
        entities = []
        
        # Phone numbers
        phone_pattern = r'\b(?:\+1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)?\d{3}[-.\s]?\d{4}\b'
        for match in re.finditer(phone_pattern, text):
            entities.append(ExtractedEntity(
                text=match.group().strip(),
                label="PHONE",
                start=match.start(),
                end=match.end()
            ))
        
        # Email addresses
        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        for match in re.finditer(email_pattern, text):
            entities.append(ExtractedEntity(
                text=match.group().strip(),
                label="EMAIL",
                start=match.start(),
                end=match.end()
            ))
        
        # US addresses (simplified pattern)
        address_pattern = r'\d+\s+[\w\s]+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Court|Ct)\.?(?:\s*(?:#|Apt|Suite|Ste)\.?\s*\w+)?'
        for match in re.finditer(address_pattern, text, re.IGNORECASE):
            entities.append(ExtractedEntity(
                text=match.group().strip(),
                label="ADDRESS",
                start=match.start(),
                end=match.end()
            ))
        
        # SSN (last 4 or full, masked)
        ssn_pattern = r'\b(?:\d{3}[-\s]?\d{2}[-\s]?\d{4}|\*{3}[-\s]?\*{2}[-\s]?\d{4})\b'
        for match in re.finditer(ssn_pattern, text):
            entities.append(ExtractedEntity(
                text=match.group().strip(),
                label="SSN",
                start=match.start(),
                end=match.end()
            ))
        
        # Dates in various formats
        date_patterns = [
            r'\b\d{1,2}/\d{1,2}/\d{2,4}\b',  # MM/DD/YYYY
            r'\b\d{1,2}-\d{1,2}-\d{2,4}\b',  # MM-DD-YYYY
            r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\b',  # Month DD, YYYY
        ]
        for pattern in date_patterns:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                entities.append(ExtractedEntity(
                    text=match.group().strip(),
                    label="DATE",
                    start=match.start(),
                    end=match.end()
                ))
        
        return entities
    
    def _get_context(self, text: str, start: int, end: int, window: int = 50) -> str:
        """Get surrounding context for an entity."""
        context_start = max(0, start - window)
        context_end = min(len(text), end + window)
        context = text[context_start:context_end]
        
        # Clean up
        context = re.sub(r'\s+', ' ', context).strip()
        
        if context_start > 0:
            context = "..." + context
        if context_end < len(text):
            context = context + "..."
        
        return context
    
    def _deduplicate(self, entities: list[ExtractedEntity]) -> list[ExtractedEntity]:
        """Remove duplicate entities."""
        seen = set()
        unique = []
        
        for entity in entities:
            key = (entity.text.lower(), entity.label)
            if key not in seen:
                seen.add(key)
                unique.append(entity)
        
        return unique
    
    def extract_user_info(self, emails: list[dict]) -> dict:
        """
        Extract user-related information from their sent emails.
        Useful for building initial profile.
        """
        all_entities = []
        
        for email in emails:
            # Focus on sent emails for user info
            if 'SENT' in email.get('labels', []):
                body = email.get('body', '')
                subject = email.get('subject', '')
                entities = self.extract_entities(f"{subject} {body}")
                all_entities.extend(entities)
        
        # Aggregate by type
        by_type = {}
        for entity in all_entities:
            if entity.label not in by_type:
                by_type[entity.label] = []
            by_type[entity.label].append(entity.text)
        
        # Find most common values (likely user's info)
        user_info = {}
        for label, values in by_type.items():
            if values:
                # Get most frequent
                from collections import Counter
                counts = Counter(values)
                most_common = counts.most_common(3)
                user_info[label] = [v for v, _ in most_common]
        
        return user_info


# Singleton instance
_extractor: Optional[EntityExtractor] = None


def get_entity_extractor() -> EntityExtractor:
    """Get singleton entity extractor."""
    global _extractor
    if _extractor is None:
        _extractor = EntityExtractor()
    return _extractor

