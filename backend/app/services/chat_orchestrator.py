import re
from typing import Dict, Any, List
from backend.app.schemas import ChatResponse, SourceCitation
from backend.app.services.retrieval import HybridRetriever, ROLE_COLLECTIONS
from backend.app.services.sql_rag import sql_rag_chain
from backend.app.services.llm import complete

retriever = HybridRetriever()

ANALYTICAL_KEYWORDS = [
    "how many contracts", "how many cases", "total contracts", "total cases",
    "total exposure", "total claim amount", "contract portfolio value",
    "how many active contracts", "how many expired contracts", "count of contracts",
    "sum of claim", "average contract value", "contracts under review count",
    "how many total active contracts", "total active contracts"
]

def is_analytical_question(question: str) -> bool:
    q_lower = question.lower()
    return any(k in q_lower for k in ANALYTICAL_KEYWORDS)

def check_role_restriction(question: str, role: str) -> bool:
    """
    Checks if a question asks for a collection the user's role has NO access to.
    """
    allowed_cols = ROLE_COLLECTIONS.get(role, ["general"])
    q_lower = question.lower()

    if "litigation" in q_lower or "settlement authority" in q_lower or "court filing" in q_lower:
        if "litigation" not in allowed_cols:
            return True
    if "compliance" in q_lower or "anti-bribery" in q_lower or "insider trading" in q_lower or "dpdp" in q_lower:
        if "compliance" not in allowed_cols:
            return True
    if "contract" in q_lower or "msa" in q_lower or "nda" in q_lower or "vendor" in q_lower:
        if "contracts" not in allowed_cols:
            return True
    if "trademark" in q_lower or "patent" in q_lower:
        if "ip" not in allowed_cols:
            return True
    return False

def process_chat(question: str, user_dict: Dict[str, Any]) -> ChatResponse:
    role = user_dict["role"]
    matters = user_dict.get("matters", [])
    allowed_collections = ROLE_COLLECTIONS.get(role, ["general"])

    # 1. Early Role restriction check for prohibited collections
    if check_role_restriction(question, role):
        collections_str = ", ".join(allowed_collections)
        return ChatResponse(
            answer=f"As a {role.replace('_', ' ')}, you do not have access to these documents. Your role is permitted to access: {collections_str}.",
            sources=[],
            retrieval_type="hybrid_rag",
            role=role,
            access_status="role_restricted"
        )

    # 2. Check if question is analytical (SQL RAG)
    if is_analytical_question(question):
        if role in ["general_counsel", "corporate_counsel"]:
            sql_res = sql_rag_chain(question, role, matters)
            return ChatResponse(
                answer=sql_res["answer"],
                sources=[],
                retrieval_type="sql_rag",
                role=role,
                access_status=sql_res["access_status"]
            )
        else:
            collections_str = ", ".join(allowed_collections)
            return ChatResponse(
                answer=f"As a {role.replace('_', ' ')}, you do not have access to query database registers. I can only answer questions from: {collections_str}.",
                sources=[],
                retrieval_type="sql_rag",
                role=role,
                access_status="role_restricted"
            )

    # 3. Hybrid RAG with Ethical Wall Filter & Cross-Encoder Reranking
    chunks = retriever.retrieve(
        query=question,
        role=role,
        matters=matters,
        top_k=10,
        rerank_top_k=3,
        mode="hybrid_rerank"
    )

    # Filter out chunks that do not meet relevance threshold
    relevant_chunks = [c for c in chunks if c.get("rerank_score", 0) > -3.5]

    if not relevant_chunks:
        return ChatResponse(
            answer="I couldn't find anything relevant in the documents you are authorised to access.",
            sources=[],
            retrieval_type="hybrid_rag",
            role=role,
            access_status="no_accessible_results"
        )

    # 4. Generate answer using retrieved permitted chunks
    context_str = "\n\n".join([
        f"--- Document: {c['source_document']} | Section: {c['section_title']} ---\n{c['text']}"
        for c in relevant_chunks
    ])

    prompt = f"""
You are CounselBot, the in-house legal AI assistant for Veridian Legal Hub.
Answer the user's question accurately using ONLY the provided context passages.
Every factual assertion should reference the document or clause if mentioned in the context.
If the context does not contain enough information to answer, state clearly that the information is not available in the authorized documents.
Never reveal the existence of walled-off matters or codenames not in the context.

Context:
{context_str}

User Question: {question}

Answer:
"""
    answer_text = complete(prompt)

    sources = [
        SourceCitation(
            source_document=c["source_document"],
            section_title=c["section_title"],
            collection=c["collection"]
        )
        for c in relevant_chunks
    ]

    return ChatResponse(
        answer=answer_text,
        sources=sources,
        retrieval_type="hybrid_rag",
        role=role,
        access_status="ok"
    )
