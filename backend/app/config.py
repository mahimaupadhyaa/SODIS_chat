
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    # Application
    APP_NAME: str = "MANTRA"
    APP_VERSION: str = "1.1.1"
    ENVIRONMENT: str = "production"
    
    # Elasticsearch
    ELASTICSEARCH_URL: str = "http://localhost:9200"
    ELASTICSEARCH_INDEX: str = "mantra_documents"
    
    # Ollama
    OLLAMA_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1:8b"
    
    # Embedding
    EMBEDDING_MODEL: str = "qwen3-embedding:latest"
    EMBEDDING_DIMENSION: int = 4096
    
    # Storage
    UPLOAD_DIR: str = "./data/uploads"
    DOCUMENT_DIR: str = "./data/documents"
    MAX_FILE_SIZE: int = 209715200  # 200MB 

    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "./logs/sodis.log"
    
    # Chunking
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 100
    

    #  Neo4j 
    NEO4J_URI: str = "bolt://mantra_neo4j:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "test12345"
    NEO4J_DATABASE: str = "neo4j"



    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings()
