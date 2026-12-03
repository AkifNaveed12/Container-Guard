"""Aggregate router for /api/v1 endpoints."""

from fastapi import APIRouter

from containerguard.api.v1.auth import router as auth_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth_router)
