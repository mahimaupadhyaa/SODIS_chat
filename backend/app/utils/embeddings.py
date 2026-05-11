from typing import List
import requests
from app.config import settings
import logging

logger = logging.getLogger(__name__)

class EmbeddingService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def _embed(self, text: str) -> List[float]:
        response = requests.post(
            f"{settings.OLLAMA_URL}/v1/embeddings",
            json={
                "model": settings.EMBEDDING_MODEL,
                "input": text
            },
            timeout=60
        )
        response.raise_for_status()

        # embedding = response.json()["embedding"]
        embedding = response.json()["data"][0]["embedding"]


        if len(embedding) != settings.EMBEDDING_DIMENSION:
            raise ValueError(
                f"Embedding dimension mismatch: "
                f"expected {settings.EMBEDDING_DIMENSION}, got {len(embedding)}"
            )

        return embedding

    def embed_text(self, text: str) -> List[float]:
        return self._embed(text)

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        return [self._embed(t) for t in texts]


embedding_service = EmbeddingService()
