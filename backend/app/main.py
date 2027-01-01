from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict, Any
from backend.app.schemas import (
    LoginRequest, LoginResponse, UserInfoResponse,
    ChatRequest, ChatResponse
)
from backend.app.services.auth import (
    authenticate_user, create_access_token, get_current_user
)
from backend.app.services.retrieval import ROLE_COLLECTIONS
from backend.app.services.chat_orchestrator import process_chat

app = FastAPI(
    title="CounselBot Legal RAG API",
    description="Role and Matter Access Controlled Legal RAG System",
    version="1.0.0"
)

# CORS middleware for Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "counselbot-api"}

@app.post("/login", response_model=LoginResponse)
def login(req: LoginRequest):
    user = authenticate_user(req.username, req.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )
    token_data = {
        "sub": user["username"],
        "role": user["role"],
        "matters": user["matters"],
        "display_name": user.get("display_name", user["username"])
    }
    token = create_access_token(token_data)
    return LoginResponse(
        access_token=token,
        token_type="bearer",
        role=user["role"],
        matters=user["matters"],
        display_name=user.get("display_name", user["username"])
    )

@app.get("/me", response_model=UserInfoResponse)
def get_me(user: Dict[str, Any] = Depends(get_current_user)):
    role = user["role"]
    collections = ROLE_COLLECTIONS.get(role, ["general"])
    return UserInfoResponse(
        username=user["username"],
        role=role,
        matters=user["matters"],
        display_name=user["display_name"],
        accessible_collections=collections
    )

@app.get("/collections/{role}", response_model=List[str])
def get_collections_by_role(role: str):
    if role not in ROLE_COLLECTIONS:
        raise HTTPException(status_code=404, detail="Role not found")
    return ROLE_COLLECTIONS[role]

@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(
    req: ChatRequest,
    user: Dict[str, Any] = Depends(get_current_user)
):
    """
    Main RAG endpoint.
    Strictly reads role and matters server-side from the verified JWT.
    Does NOT accept role or matters from the request body.
    """
    return process_chat(req.question, user)
