from pydantic import BaseModel
from typing import List, Optional, Any

class LoginRequest(BaseModel):
    username: str
    password: str

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    matters: List[str]
    display_name: str

class UserInfoResponse(BaseModel):
    username: str
    role: str
    matters: List[str]
    display_name: str
    accessible_collections: List[str]

class ChatRequest(BaseModel):
    question: str

class SourceCitation(BaseModel):
    source_document: str
    section_title: str
    collection: str

class ChatResponse(BaseModel):
    answer: str
    sources: List[SourceCitation]
    retrieval_type: str  # "hybrid_rag" or "sql_rag"
    role: str
    access_status: str  # "ok", "role_restricted", "no_accessible_results"
