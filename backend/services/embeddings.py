"""
Embeddings Service
Generate embeddings using Gemini via OpenRouter for semantic search.
"""

from typing import Optional
from openai import OpenAI

from backend.config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL


class EmbeddingsService:
    """Service for generating text embeddings."""
    
    def __init__(self):
        self.client = OpenAI(
            api_key=OPENROUTER_API_KEY,
            base_url=OPENROUTER_BASE_URL,
        )
        # Using a model that supports embeddings via OpenRouter
        # Note: OpenRouter may not support embeddings directly, so we use a workaround
        self.model = "google/gemini-2.5-flash"
        self.embedding_dim = 768
    
    def get_embedding(self, text: str) -> Optional[list[float]]:
        """
        Get embedding for a single text.
        
        Since OpenRouter may not support embeddings directly,
        we use a creative approach: ask the model to summarize
        the text into key features, then use a hash-based embedding.
        
        For production, consider using a dedicated embedding API like:
        - OpenAI's text-embedding-3-small
        - Voyage AI
        - Local sentence-transformers
        """
        if not text or not text.strip():
            return None
        
        try:
            # For now, use a simple hash-based approach
            # In production, use a proper embedding model
            return self._simple_embedding(text)
        except Exception as e:
            print(f"Error generating embedding: {e}")
            return None
    
    def get_embeddings_batch(self, texts: list[str]) -> list[Optional[list[float]]]:
        """Get embeddings for multiple texts."""
        return [self.get_embedding(text) for text in texts]
    
    def _simple_embedding(self, text: str) -> list[float]:
        """
        Generate a simple embedding using character n-grams.
        This is a placeholder - in production, use a real embedding model.
        """
        import hashlib
        import struct
        
        # Normalize text
        text = text.lower().strip()
        
        # Generate n-grams
        ngrams = []
        for n in [2, 3, 4]:
            for i in range(len(text) - n + 1):
                ngrams.append(text[i:i+n])
        
        # Hash n-grams to fixed dimensions
        embedding = [0.0] * self.embedding_dim
        
        for ngram in ngrams:
            h = hashlib.md5(ngram.encode()).digest()
            for i in range(min(len(h) // 4, self.embedding_dim)):
                val = struct.unpack('f', h[i*4:(i+1)*4])[0]
                # Normalize to reasonable range
                val = (val % 2) - 1
                idx = i % self.embedding_dim
                embedding[idx] += val / len(ngrams)
        
        # Normalize
        norm = sum(x*x for x in embedding) ** 0.5
        if norm > 0:
            embedding = [x / norm for x in embedding]
        
        return embedding
    
    def similarity(self, emb1: list[float], emb2: list[float]) -> float:
        """Calculate cosine similarity between two embeddings."""
        if not emb1 or not emb2:
            return 0.0
        
        dot = sum(a * b for a, b in zip(emb1, emb2))
        norm1 = sum(a * a for a in emb1) ** 0.5
        norm2 = sum(b * b for b in emb2) ** 0.5
        
        if norm1 == 0 or norm2 == 0:
            return 0.0
        
        return dot / (norm1 * norm2)


# Singleton instance
_embeddings_service: Optional[EmbeddingsService] = None


def get_embeddings_service() -> EmbeddingsService:
    """Get singleton embeddings service."""
    global _embeddings_service
    if _embeddings_service is None:
        _embeddings_service = EmbeddingsService()
    return _embeddings_service

