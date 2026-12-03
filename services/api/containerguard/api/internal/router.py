"""Aggregate router for /internal/v1 service endpoints."""

from fastapi import APIRouter

from containerguard.api.internal.hostagent import router as hostagent_router

api_internal_router = APIRouter(prefix="/internal/v1")
api_internal_router.include_router(hostagent_router)
