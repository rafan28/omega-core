from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
import asyncio

from api.models import ChatRequest, ChatResponse
from api.dependencies import get_context_builder
from jarvis.chat import JarvisChat
from jarvis.context import ContextBuilder

router = APIRouter()

# One JarvisChat instance per API session
# In a real multi-user system you'd manage this per user
_jarvis_chat = None

def get_chat():
    global _jarvis_chat
    if _jarvis_chat is None:
        _jarvis_chat = JarvisChat()
    return _jarvis_chat


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    context_builder: ContextBuilder = Depends(get_context_builder)
):
    """
    Send a message to Jarvis and get a response.
    Optionally injects activity context for memory-aware answers.
    """
    jarvis = get_chat()

    # Retrieve context if requested
    context = None
    if request.use_context:
        try:
            context = context_builder.build_prompt_context(request.message)
        except Exception as e:
            print(f"[Chat] Context retrieval failed: {e}")
            # Don't fail the request — just proceed without context

    # Get response from LLM
    try:
        reply = jarvis.chat(request.message, context=context)
    except Exception as e:
        from omega.ai.ollama_status import format_ollama_error
        raise HTTPException(status_code=500, detail=format_ollama_error(e))

    return ChatResponse(
        reply=reply,
        context_used=context is not None,
        token_estimate=jarvis.get_history_token_estimate()
    )


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    context_builder: ContextBuilder = Depends(get_context_builder)
):
    """
    Send a message to Jarvis and get a streaming response.
    Returns Server-Sent Events (SSE) format.
    """
    jarvis = get_chat()

    context = None
    if request.use_context:
        try:
            context = context_builder.build_prompt_context(request.message)
        except Exception as e:
            print(f"[Chat] Context retrieval failed: {e}")

    def generate():
        """Generator that yields SSE-formatted chunks."""
        try:
            import ollama
            from jarvis.config import get

            messages = jarvis._build_messages(request.message, context)
            stream = ollama.chat(
                model=get("model", "llama3.2"),
                messages=messages,
                stream=True
            )

            full_reply = ""
            for chunk in stream:
                token = chunk["message"]["content"]
                full_reply += token
                # SSE format: data: <content>\n\n
                yield f"data: {token}\n\n"

            # Store the complete reply in history
            jarvis.conversation_history.append({
                "role": "assistant",
                "content": full_reply
            })

            # Signal completion
            yield "data: [DONE]\n\n"

        except Exception as e:
            from omega.ai.ollama_status import format_ollama_error
            yield f"data: [ERROR] {format_ollama_error(e)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no"
        }
    )


@router.delete("/history")
async def clear_history():
    """Clear the current conversation history."""
    jarvis = get_chat()
    jarvis.clear_history()
    return {"message": "Conversation history cleared."}


@router.get("/history")
async def get_history():
    """Get the current conversation history."""
    jarvis = get_chat()
    return {
        "history": jarvis.conversation_history,
        "length": len(jarvis.conversation_history),
        "token_estimate": jarvis.get_history_token_estimate()
    }


@router.get("/status")
async def chat_status():
    """Get current chat session status."""
    jarvis = get_chat()
    return {
        "model": jarvis.model,
        "history_length": len(jarvis.conversation_history),
        "token_estimate": jarvis.get_history_token_estimate()
    }