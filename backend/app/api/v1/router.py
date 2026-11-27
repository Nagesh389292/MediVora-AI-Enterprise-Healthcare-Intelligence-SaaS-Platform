from fastapi import APIRouter
from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.api.v1.patients import router as patients_router
from app.api.v1.vitals import router as vitals_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.encounters import router as encounters_router
from app.api.v1.labs import router as labs_router
from app.api.v1.appointments import router as appointments_router
from app.api.v1.intelligence import router as intelligence_router
from app.api.v1.sentinel import router as sentinel_router
from app.api.v1.patient_journey import router as patient_journey_router
from app.api.v1.care_companion import router as care_companion_router
from app.api.v1.predictive_intelligence import router as predictive_intelligence_router
from app.api.v1.security_privacy import router as security_privacy_router
from app.api.v1.fhir import router as fhir_router
from app.api.v1.interoperability import router as interoperability_router
from app.api.v1.saas.router import router as saas_router

api_v1_router = APIRouter(prefix="/api/v1")

api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(patients_router)
api_v1_router.include_router(vitals_router)
api_v1_router.include_router(dashboard_router)
api_v1_router.include_router(encounters_router)
api_v1_router.include_router(labs_router)
api_v1_router.include_router(appointments_router)
api_v1_router.include_router(intelligence_router)
api_v1_router.include_router(sentinel_router)
api_v1_router.include_router(patient_journey_router)
api_v1_router.include_router(care_companion_router)
api_v1_router.include_router(predictive_intelligence_router)
api_v1_router.include_router(security_privacy_router)
api_v1_router.include_router(fhir_router)
api_v1_router.include_router(interoperability_router)
api_v1_router.include_router(saas_router)

