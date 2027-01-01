import os
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    LLM_PROVIDER: str = "groq"
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-1.5-flash"
    
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    
    JWT_SECRET_KEY: str = "counselbot-super-secure-secret-key-replace-in-prod-12345"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    
    QDRANT_STORAGE_PATH: str = "./backend/qdrant_storage"
    QDRANT_COLLECTION_NAME: str = "counselbot_documents"
    
    DATABASE_PATH: str = "./veridian_legal_dataset/veridian_legal.db"
    MANIFEST_PATH: str = "./veridian_legal_dataset/manifest.json"
    USERS_SEED_PATH: str = "./veridian_legal_dataset/users_seed.json"
    
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    FRONTEND_PORT: int = 3000

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
