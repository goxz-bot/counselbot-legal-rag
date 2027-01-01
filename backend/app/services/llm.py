import os
from groq import Groq
from backend.app.config import settings

def get_llm_client():
    if settings.LLM_PROVIDER == "groq":
        if not settings.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not set in environment or .env")
        return Groq(api_key=settings.GROQ_API_KEY)
    raise ValueError(f"Unsupported LLM provider: {settings.LLM_PROVIDER}")

def complete(prompt: str, system_prompt: str = "You are CounselBot, an expert legal AI assistant for Veridian Legal Hub.") -> str:
    if settings.LLM_PROVIDER == "groq":
        client = get_llm_client()
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ]
        response = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=messages,
            temperature=0.1
        )
        return response.choices[0].message.content or ""
    raise ValueError(f"Provider {settings.LLM_PROVIDER} not implemented")
