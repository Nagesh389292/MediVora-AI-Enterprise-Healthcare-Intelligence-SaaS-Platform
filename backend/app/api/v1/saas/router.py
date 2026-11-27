"""MediVora Phase 7 SaaS Control Plane Aggregator Router."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.saas.admin import router as admin_router
from app.api.v1.saas.branding import router as branding_router
from app.api.v1.saas.entitlements import router as entitlements_router
from app.api.v1.saas.offboarding import router as offboarding_router
from app.api.v1.saas.plans import router as plans_router
from app.api.v1.saas.subscriptions import router as subscriptions_router
from app.api.v1.saas.support_tickets import router as support_tickets_router
from app.api.v1.saas.tenants import router as tenants_router
from app.api.v1.saas.usage import router as usage_router
from app.api.v1.saas.webhooks import router as webhooks_router

router = APIRouter(prefix="/saas")

router.include_router(plans_router)
router.include_router(tenants_router)
router.include_router(subscriptions_router)
router.include_router(entitlements_router)
router.include_router(usage_router)
router.include_router(offboarding_router)
router.include_router(support_tickets_router)
router.include_router(branding_router)
router.include_router(admin_router)
router.include_router(webhooks_router)
