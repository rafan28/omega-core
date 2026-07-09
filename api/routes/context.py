from fastapi import APIRouter

router = APIRouter()

@router.get("/")
async def context_info():
    return {"message": "Context endpoint."}