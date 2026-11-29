from fastapi import APIRouter

from app.api.agents import router as agents_router
from app.api.datasets import router as datasets_router
from app.api.experiments import router as experiments_router
from app.api.inspector import router as inspector_router
from app.api.operations import router as operations_router
from app.api.runtime import router as runtime_router

api_router = APIRouter()
api_router.include_router(agents_router)
api_router.include_router(runtime_router)
api_router.include_router(datasets_router)
api_router.include_router(experiments_router)
api_router.include_router(operations_router)
api_router.include_router(inspector_router)
