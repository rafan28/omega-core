from fastapi import APIRouter

router = APIRouter()

@router.get("/")
async def memory_info():
    return {"message": "Memory endpoint."}