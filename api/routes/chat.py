from fastapi import APIRouter

router = APIRouter()

@router.get("/")
async def chat_info():
    return {"message": "Chat endpoint. Use POST /chat to send a message."}