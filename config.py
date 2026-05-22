"""
Provider factory — reads LLM_PROVIDER from .env and returns the correct
LangChain model objects. All agents import from here; no agent hardcodes a provider.
"""

import os
from dotenv import load_dotenv

load_dotenv()

_PROVIDER = os.getenv("LLM_PROVIDER", "openai").lower()


def get_llm(temperature: float = 0.0):
    """Return the configured chat model."""
    if _PROVIDER == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            model=os.getenv("OPENAI_LLM_MODEL", "gpt-4.1-nano"),
            temperature=temperature,
        )
    elif _PROVIDER == "free":
        from langchain_ollama import ChatOllama
        return ChatOllama(
            model=os.getenv("OLLAMA_LLM_MODEL", "llama3.2"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=temperature,
        )
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: '{_PROVIDER}'. Use 'openai' or 'free'.")


def get_embeddings():
    """Return the configured embedding model."""
    if _PROVIDER == "openai":
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(
            model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        )
    elif _PROVIDER == "free":
        from langchain_community.embeddings import SentenceTransformerEmbeddings
        return SentenceTransformerEmbeddings(model_name="all-MiniLM-L6-v2")
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: '{_PROVIDER}'. Use 'openai' or 'free'.")
