"""
Phase 6E FHIR R4 REST Facade Router (Owned by Agent 1).

Provides:
- GET  /api/v1/fhir/metadata -> R4 CapabilityStatement
- POST /api/v1/fhir and POST /api/v1/fhir/Bundle -> batch & atomic transaction Bundles
- GET  /api/v1/fhir/{resource_type} -> paginated R4 searchset Bundle
- GET  /api/v1/fhir/{resource_type}/{resource_id} -> single R4 resource + ETag
- GET  /api/v1/fhir/{resource_type}/{resource_id}/_history -> R4 history Bundle
- POST /api/v1/fhir/{resource_type} -> create supported resources (201 + ETag)
- PUT  /api/v1/fhir/{resource_type}/{resource_id} -> update with If-Match optimistic locking (412 OperationOutcome)
"""
from __future__ import annotations

from typing import Any, Callable, Coroutine, Dict, Optional

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import oauth2_scheme
from app.core.database import get_db
from app.interoperability.auth.smart import SmartPrincipal, require_smart_scope
from app.interoperability.fhir.bundle_service import (
    FhirOperationError,
    create_fhir_resource,
    process_fhir_bundle,
    read_fhir_resource,
    read_fhir_resource_history,
    search_fhir_resources,
    update_fhir_resource,
)
from app.interoperability.fhir.mappers import (
    FHIR_MEDIA_TYPE,
    SUPPORTED_RESOURCE_TYPES,
    build_capability_statement,
    build_operation_outcome,
)

router = APIRouter(prefix="/fhir", tags=["FHIR R4 Interoperability"])


def _smart_guard_for_path(action: str) -> Callable[..., Coroutine[Any, Any, SmartPrincipal]]:
    async def _dep(
        resource_type: str,
        token: str = Depends(oauth2_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> SmartPrincipal:
        target_type = resource_type if resource_type in SUPPORTED_RESOURCE_TYPES else "Patient"
        guard = require_smart_scope(resource_type=target_type, action=action)
        return await guard(token=token, db=db)

    return _dep


def _fhir_response(
    content: Dict[str, Any],
    status_code: int = 200,
    headers: Optional[Dict[str, str]] = None,
) -> JSONResponse:
    return JSONResponse(
        content=content,
        status_code=status_code,
        media_type=FHIR_MEDIA_TYPE,
        headers=headers,
    )


def _outcome_response(exc: FhirOperationError) -> JSONResponse:
    return _fhir_response(
        build_operation_outcome(
            severity=exc.severity,
            code=exc.issue_code,
            diagnostics=exc.diagnostics,
            expression=exc.expression,
        ),
        status_code=exc.status_code,
    )


async def _parse_json_body(request: Request) -> Dict[str, Any]:
    try:
        body = await request.json()
    except Exception as exc:
        raise FhirOperationError(400, "invalid", f"Invalid JSON payload: {exc}") from exc
    if not isinstance(body, dict):
        raise FhirOperationError(422, "structure", "FHIR request payload must be a JSON object.")
    return body


@router.get("/metadata")
async def get_fhir_metadata(request: Request) -> JSONResponse:
    """Return FHIR R4 CapabilityStatement (unauthenticated discovery per FHIR specification)."""
    cap = build_capability_statement(str(request.base_url))
    return _fhir_response(cap, status_code=200)


@router.post("")
@router.post("/Bundle")
async def submit_fhir_bundle(
    request: Request,
    principal: SmartPrincipal = Depends(require_smart_scope(resource_type="Bundle", action="write")),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Execute FHIR R4 batch or atomic transaction Bundle."""
    try:
        payload = await _parse_json_body(request)
        result = await process_fhir_bundle(db, principal, payload, str(request.base_url))
        await db.commit()
        return _fhir_response(result, status_code=200)
    except FhirOperationError as exc:
        await db.rollback()
        return _outcome_response(exc)


@router.get("/{resource_type}")
async def search_fhir_type(
    resource_type: str,
    request: Request,
    _count: int = Query(default=50),
    _offset: int = Query(default=0),
    principal: SmartPrincipal = Depends(_smart_guard_for_path("read")),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Search tenant-scoped FHIR R4 resources returning an R4 searchset Bundle."""
    try:
        params = {
            k: v
            for k, v in request.query_params.items()
            if k not in {"_count", "_offset"}
        }
        bundle = await search_fhir_resources(
            db,
            principal,
            resource_type,
            params=params,
            base_url=str(request.base_url),
            count=_count,
            offset=_offset,
        )
        return _fhir_response(bundle, status_code=200)
    except FhirOperationError as exc:
        return _outcome_response(exc)


@router.get("/{resource_type}/{resource_id}/_history")
async def get_fhir_resource_history(
    resource_type: str,
    resource_id: str,
    request: Request,
    principal: SmartPrincipal = Depends(_smart_guard_for_path("read")),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Return recorded FHIR R4 version history Bundle for a single resource."""
    try:
        bundle = await read_fhir_resource_history(
            db, principal, resource_type, resource_id, base_url=str(request.base_url)
        )
        return _fhir_response(bundle, status_code=200)
    except FhirOperationError as exc:
        return _outcome_response(exc)


@router.get("/{resource_type}/{resource_id}")
async def read_fhir_single(
    resource_type: str,
    resource_id: str,
    principal: SmartPrincipal = Depends(_smart_guard_for_path("read")),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Read a single tenant-scoped FHIR R4 resource with ETag version header."""
    try:
        res_dict, ver_id = await read_fhir_resource(db, principal, resource_type, resource_id)
        return _fhir_response(res_dict, status_code=200, headers={"ETag": f'W/"{ver_id}"'})
    except FhirOperationError as exc:
        return _outcome_response(exc)


@router.post("/{resource_type}", status_code=201)
async def create_fhir_single(
    resource_type: str,
    request: Request,
    principal: SmartPrincipal = Depends(_smart_guard_for_path("write")),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Create a supported FHIR R4 resource mapped directly to PostgreSQL ORM tables."""
    try:
        payload = await _parse_json_body(request)
        created, ver_id = await create_fhir_resource(db, principal, resource_type, payload)
        await db.commit()
        loc = f"{str(request.base_url).rstrip('/')}/api/v1/fhir/{resource_type}/{created['id']}/_history/{ver_id}"
        return _fhir_response(
            created,
            status_code=201,
            headers={"ETag": f'W/"{ver_id}"', "Location": loc},
        )
    except FhirOperationError as exc:
        await db.rollback()
        return _outcome_response(exc)


@router.put("/{resource_type}/{resource_id}")
async def update_fhir_single(
    resource_type: str,
    resource_id: str,
    request: Request,
    if_match: Optional[str] = Header(default=None, alias="If-Match"),
    principal: SmartPrincipal = Depends(_smart_guard_for_path("write")),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Update a supported FHIR R4 resource enforcing If-Match ETag optimistic locking."""
    try:
        payload = await _parse_json_body(request)
        updated, ver_id = await update_fhir_resource(
            db, principal, resource_type, resource_id, payload, if_match=if_match
        )
        await db.commit()
        return _fhir_response(
            updated,
            status_code=200,
            headers={"ETag": f'W/"{ver_id}"'},
        )
    except FhirOperationError as exc:
        await db.rollback()
        return _outcome_response(exc)
