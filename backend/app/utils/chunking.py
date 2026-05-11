from typing import List, Dict
from langchain.text_splitter import RecursiveCharacterTextSplitter
from app.config import settings

class ChunkingService:
    def __init__(self):
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""]
        )
    
    def chunk_text(self, text: str, metadata: Dict = None) -> List[Dict]:
        """Split text into chunks with metadata"""
        chunks = self.text_splitter.split_text(text)
        
        chunk_objects = []
        for i, chunk_text in enumerate(chunks):
            chunk_obj = {
                "text": chunk_text,
                "chunk_id": i,
                "metadata": metadata or {}
            }
            chunk_objects.append(chunk_obj)
        
        return chunk_objects

chunking_service = ChunkingService()
