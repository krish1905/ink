"""
Knowledge Graph Service
Neo4j operations for storing and querying user knowledge.
"""

from typing import Optional
from neo4j import GraphDatabase, Driver
from pydantic import BaseModel
from datetime import datetime

from backend.config import NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD


class UserProfile(BaseModel):
    """User profile data."""
    email: str
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    date_of_birth: Optional[str] = None
    # Additional properties can be added dynamically


class Contact(BaseModel):
    """Contact from Gmail."""
    email: str
    name: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None


class Entity(BaseModel):
    """Extracted entity from emails."""
    name: str
    entity_type: str  # PERSON, ORG, GPE, DATE, MONEY, etc.
    context: Optional[str] = None
    source_email_id: Optional[str] = None


class KnowledgeGraphService:
    """Service for interacting with Neo4j knowledge graph."""
    
    def __init__(self):
        self._driver: Optional[Driver] = None
    
    @property
    def driver(self) -> Driver:
        if self._driver is None:
            self._driver = GraphDatabase.driver(
                NEO4J_URI,
                auth=(NEO4J_USER, NEO4J_PASSWORD)
            )
        return self._driver
    
    def close(self):
        if self._driver:
            self._driver.close()
            self._driver = None
    
    def init_schema(self):
        """Initialize database schema with constraints and indexes."""
        with self.driver.session() as session:
            # Unique constraints
            session.run("""
                CREATE CONSTRAINT user_email IF NOT EXISTS
                FOR (u:User) REQUIRE u.email IS UNIQUE
            """)
            session.run("""
                CREATE CONSTRAINT contact_email IF NOT EXISTS
                FOR (c:Contact) REQUIRE c.email IS UNIQUE
            """)
            session.run("""
                CREATE CONSTRAINT org_name IF NOT EXISTS
                FOR (o:Organization) REQUIRE o.name IS UNIQUE
            """)
            
            # Indexes for fast lookup
            session.run("""
                CREATE INDEX entity_name IF NOT EXISTS
                FOR (e:Entity) ON (e.name)
            """)
            session.run("""
                CREATE INDEX entity_type IF NOT EXISTS
                FOR (e:Entity) ON (e.type)
            """)
            session.run("""
                CREATE INDEX property_key IF NOT EXISTS
                FOR (p:Property) ON (p.key)
            """)
            
            # Vector index for semantic search (Neo4j 5.x)
            try:
                session.run("""
                    CREATE VECTOR INDEX email_embeddings IF NOT EXISTS
                    FOR (e:Email) ON (e.embedding)
                    OPTIONS {indexConfig: {
                        `vector.dimensions`: 768,
                        `vector.similarity_function`: 'cosine'
                    }}
                """)
            except Exception:
                # Vector index might already exist or not be supported
                pass
    
    # ==================== User Operations ====================
    
    def create_or_update_user(self, user: UserProfile) -> dict:
        """Create or update user node."""
        with self.driver.session() as session:
            result = session.run("""
                MERGE (u:User {email: $email})
                SET u.name = $name,
                    u.phone = $phone,
                    u.address = $address,
                    u.city = $city,
                    u.state = $state,
                    u.zip_code = $zip_code,
                    u.date_of_birth = $date_of_birth,
                    u.updated_at = datetime()
                RETURN u
            """, **user.model_dump())
            record = result.single()
            return dict(record["u"]) if record else {}
    
    def get_user(self, email: str) -> Optional[dict]:
        """Get user by email."""
        with self.driver.session() as session:
            result = session.run("""
                MATCH (u:User {email: $email})
                RETURN u
            """, email=email)
            record = result.single()
            return dict(record["u"]) if record else None
    
    def set_user_property(self, user_email: str, key: str, value: str) -> None:
        """Set a custom property for a user."""
        with self.driver.session() as session:
            session.run("""
                MATCH (u:User {email: $email})
                MERGE (p:Property {key: $key})
                SET p.value = $value
                MERGE (u)-[:HAS_PROPERTY]->(p)
            """, email=user_email, key=key, value=value)
    
    def get_user_properties(self, user_email: str) -> dict:
        """Get all properties for a user."""
        with self.driver.session() as session:
            result = session.run("""
                MATCH (u:User {email: $email})-[:HAS_PROPERTY]->(p:Property)
                RETURN p.key as key, p.value as value
            """, email=user_email)
            return {record["key"]: record["value"] for record in result}
    
    # ==================== Contact Operations ====================
    
    def add_contact(self, user_email: str, contact: Contact) -> None:
        """Add a contact and link to user."""
        with self.driver.session() as session:
            session.run("""
                MATCH (u:User {email: $user_email})
                MERGE (c:Contact {email: $contact_email})
                SET c.name = $name, c.phone = $phone
                MERGE (u)-[:KNOWS]->(c)
                
                WITH c
                WHERE $company IS NOT NULL AND $company <> ''
                MERGE (o:Organization {name: $company})
                MERGE (c)-[:WORKS_AT]->(o)
            """, 
                user_email=user_email,
                contact_email=contact.email,
                name=contact.name,
                phone=contact.phone,
                company=contact.company
            )
    
    def get_user_contacts(self, user_email: str, limit: int = 100) -> list[dict]:
        """Get contacts for a user."""
        with self.driver.session() as session:
            result = session.run("""
                MATCH (u:User {email: $email})-[:KNOWS]->(c:Contact)
                OPTIONAL MATCH (c)-[:WORKS_AT]->(o:Organization)
                RETURN c.email as email, c.name as name, c.phone as phone, 
                       o.name as company
                LIMIT $limit
            """, email=user_email, limit=limit)
            return [dict(record) for record in result]
    
    # ==================== Entity Operations ====================
    
    def add_entity(self, user_email: str, entity: Entity) -> None:
        """Add an extracted entity and link to user."""
        with self.driver.session() as session:
            session.run("""
                MATCH (u:User {email: $user_email})
                MERGE (e:Entity {name: $name, type: $type})
                MERGE (u)-[r:MENTIONED]->(e)
                SET r.context = $context,
                    r.source_email_id = $source_email_id,
                    r.mentioned_at = datetime()
            """,
                user_email=user_email,
                name=entity.name,
                type=entity.entity_type,
                context=entity.context,
                source_email_id=entity.source_email_id
            )
    
    def get_entities_by_type(self, user_email: str, entity_type: str) -> list[dict]:
        """Get entities of a specific type for a user."""
        with self.driver.session() as session:
            result = session.run("""
                MATCH (u:User {email: $email})-[r:MENTIONED]->(e:Entity {type: $type})
                RETURN e.name as name, e.type as type, r.context as context
                ORDER BY r.mentioned_at DESC
            """, email=user_email, type=entity_type)
            return [dict(record) for record in result]
    
    # ==================== Email Operations ====================
    
    def add_email(self, user_email: str, email_id: str, subject: str, 
                  body_snippet: str, sender: str, date: str,
                  embedding: Optional[list[float]] = None) -> None:
        """Add email metadata to graph."""
        with self.driver.session() as session:
            params = {
                "user_email": user_email,
                "email_id": email_id,
                "subject": subject,
                "body_snippet": body_snippet[:500],  # Limit size
                "sender": sender,
                "date": date,
            }
            
            if embedding:
                params["embedding"] = embedding
                session.run("""
                    MATCH (u:User {email: $user_email})
                    MERGE (e:Email {id: $email_id})
                    SET e.subject = $subject,
                        e.body_snippet = $body_snippet,
                        e.sender = $sender,
                        e.date = $date,
                        e.embedding = $embedding
                    MERGE (u)-[:RECEIVED]->(e)
                    
                    WITH e
                    MERGE (c:Contact {email: $sender})
                    MERGE (e)-[:FROM]->(c)
                """, **params)
            else:
                session.run("""
                    MATCH (u:User {email: $user_email})
                    MERGE (e:Email {id: $email_id})
                    SET e.subject = $subject,
                        e.body_snippet = $body_snippet,
                        e.sender = $sender,
                        e.date = $date
                    MERGE (u)-[:RECEIVED]->(e)
                    
                    WITH e
                    MERGE (c:Contact {email: $sender})
                    MERGE (e)-[:FROM]->(c)
                """, **params)
    
    # ==================== Query Operations ====================
    
    def get_user_knowledge_summary(self, user_email: str) -> dict:
        """Get a summary of user's knowledge graph."""
        with self.driver.session() as session:
            result = session.run("""
                MATCH (u:User {email: $email})
                OPTIONAL MATCH (u)-[:KNOWS]->(c:Contact)
                OPTIONAL MATCH (u)-[:MENTIONED]->(e:Entity)
                OPTIONAL MATCH (u)-[:RECEIVED]->(m:Email)
                OPTIONAL MATCH (u)-[:HAS_PROPERTY]->(p:Property)
                RETURN u,
                       count(DISTINCT c) as contact_count,
                       count(DISTINCT e) as entity_count,
                       count(DISTINCT m) as email_count,
                       count(DISTINCT p) as property_count
            """, email=user_email)
            record = result.single()
            if not record:
                return {}
            return {
                "user": dict(record["u"]) if record["u"] else {},
                "contact_count": record["contact_count"],
                "entity_count": record["entity_count"],
                "email_count": record["email_count"],
                "property_count": record["property_count"],
            }
    
    def query_for_form_field(self, user_email: str, field_label: str) -> Optional[str]:
        """
        Query knowledge graph to find a value for a form field.
        Uses semantic matching on field labels.
        """
        # Map common field labels to user properties
        field_mapping = {
            "name": "name",
            "full name": "name",
            "print name": "name",
            "your name": "name",
            "buyer name": "name",
            "applicant name": "name",
            "email": "email",
            "email address": "email",
            "phone": "phone",
            "phone number": "phone",
            "telephone": "phone",
            "address": "address",
            "street address": "address",
            "mailing address": "address",
            "city": "city",
            "state": "state",
            "zip": "zip_code",
            "zip code": "zip_code",
            "postal code": "zip_code",
            "date of birth": "date_of_birth",
            "dob": "date_of_birth",
            "birth date": "date_of_birth",
        }
        
        # Normalize field label
        normalized = field_label.lower().strip()
        
        # Check direct mapping
        if normalized in field_mapping:
            prop_name = field_mapping[normalized]
            user = self.get_user(user_email)
            if user and prop_name in user:
                return user[prop_name]
        
        # Check custom properties
        properties = self.get_user_properties(user_email)
        if normalized in properties:
            return properties[normalized]
        
        # Partial match on properties
        for key, value in properties.items():
            if normalized in key.lower() or key.lower() in normalized:
                return value
        
        return None
    
    def get_all_user_knowledge(self, user_email: str) -> dict:
        """Get ALL knowledge about a user for intelligent form filling."""
        user = self.get_user(user_email) or {}
        properties = self.get_user_properties(user_email)
        contacts = self.get_user_contacts(user_email, limit=20)
        
        # Get recent entities
        entities = {}
        for entity_type in ["PERSON", "ORG", "GPE", "DATE", "MONEY"]:
            ents = self.get_entities_by_type(user_email, entity_type)
            if ents:
                entities[entity_type] = ents[:10]  # Top 10 of each type
        
        return {
            "profile": {
                "name": user.get("name"),
                "email": user.get("email"),
                "phone": user.get("phone"),
                "address": user.get("address"),
                "city": user.get("city"),
                "state": user.get("state"),
                "zip_code": user.get("zip_code"),
                "date_of_birth": user.get("date_of_birth"),
            },
            "custom_properties": properties,
            "contacts": [
                {"name": c.get("name"), "email": c.get("email"), "company": c.get("company")}
                for c in contacts[:10]
            ],
            "entities": entities,
        }
    
    def semantic_search_emails(self, user_email: str, query_embedding: list[float], 
                                limit: int = 5) -> list[dict]:
        """Search emails using vector similarity."""
        with self.driver.session() as session:
            result = session.run("""
                MATCH (u:User {email: $email})-[:RECEIVED]->(e:Email)
                WHERE e.embedding IS NOT NULL
                WITH e, gds.similarity.cosine(e.embedding, $query_embedding) AS score
                ORDER BY score DESC
                LIMIT $limit
                RETURN e.id as id, e.subject as subject, e.body_snippet as snippet, 
                       e.sender as sender, e.date as date, score
            """, email=user_email, query_embedding=query_embedding, limit=limit)
            return [dict(record) for record in result]


# Singleton instance
_kg_service: Optional[KnowledgeGraphService] = None


def get_knowledge_graph() -> KnowledgeGraphService:
    """Get singleton knowledge graph service."""
    global _kg_service
    if _kg_service is None:
        _kg_service = KnowledgeGraphService()
    return _kg_service

