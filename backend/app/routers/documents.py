from __future__ import annotations

import hashlib
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import CompanyContext, client_ip, require_permission
from ..models import (
    Document,
    Expense,
    LPO,
    Project,
    PurchaseRequest,
    SiteReport,
)
from ..schemas import DocumentOut, PageOut
from ..serializers import document_out
from ..services import audit, storage

router = APIRouter(prefix="/documents", tags=["documents"])

ENTITY_MODELS = {
    "site_report": SiteReport,
    "expense": Expense,
    "purchase_request": PurchaseRequest,
    "lpo": LPO,
    "project": Project,
}


def _document(db: Session, company_id: str, document_id: str) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.company_id != company_id:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("", response_model=PageOut)
def list_documents(
    project_id: Optional[str] = None,
    category: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: CompanyContext = Depends(require_permission("documents.read")),
    db: Session = Depends(get_db),
):
    query = select(Document).where(Document.company_id == ctx.company.id)
    if project_id:
        query = query.where(Document.project_id == project_id)
    if category:
        query = query.where(Document.category == category)
    if entity_type:
        query = query.where(Document.entity_type == entity_type)
    if entity_id:
        query = query.where(Document.entity_id == entity_id)
    if search:
        query = query.where(
            or_(Document.name.ilike(f"%{search}%"), Document.category.ilike(f"%{search}%"))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Document.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageOut(
        items=[document_out(db, row).model_dump() for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=DocumentOut, status_code=201)
def upload_document(
    request: Request,
    file: UploadFile = File(...),
    project_id: Optional[str] = Form(default=None),
    entity_type: str = Form(default=""),
    entity_id: Optional[str] = Form(default=None),
    category: str = Form(default="General"),
    ctx: CompanyContext = Depends(require_permission("documents.write")),
    db: Session = Depends(get_db),
):
    if project_id:
        project = db.get(Project, project_id)
        if project is None or project.company_id != ctx.company.id:
            raise HTTPException(status_code=400, detail="Project not found")

    entity_type = (entity_type or "").strip()[:40]
    if entity_type:
        model = ENTITY_MODELS.get(entity_type)
        if model is None:
            raise HTTPException(status_code=400, detail="Unsupported document link type")
        if not entity_id:
            raise HTTPException(status_code=400, detail="entity_id is required")
        entity = db.get(model, entity_id)
        if entity is None or entity.company_id != ctx.company.id:
            raise HTTPException(status_code=400, detail="Linked record not found")
        if entity_type == "site_report" and not project_id:
            project_id = entity.project_id

    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit")
    key, safe_name, size, checksum = storage.save_upload(ctx.company.id, file.filename or "file", data)

    document = Document(
        company_id=ctx.company.id,
        project_id=project_id,
        entity_type=entity_type,
        entity_id=entity_id if entity_type else None,
        name=safe_name,
        category=(category or "General").strip()[:60],
        content_type=storage.content_type_for(safe_name),
        size_bytes=size,
        storage_key=key,
        checksum=checksum,
        uploaded_by=ctx.user.id,
    )
    db.add(document)
    db.flush()
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "document.uploaded",
        "document",
        document.id,
        {"name": safe_name, "size": size, "category": document.category},
        client_ip(request),
    )
    db.commit()
    db.refresh(document)
    return document_out(db, document)


@router.get("/{document_id}", response_model=DocumentOut)
def read_document(
    document_id: str,
    ctx: CompanyContext = Depends(require_permission("documents.read")),
    db: Session = Depends(get_db),
):
    return document_out(db, _document(db, ctx.company.id, document_id))


@router.get("/{document_id}/download")
def download_document(
    document_id: str,
    ctx: CompanyContext = Depends(require_permission("documents.read")),
    db: Session = Depends(get_db),
):
    document = _document(db, ctx.company.id, document_id)
    if settings.storage_backend == "s3":
        url = storage.presigned_url(document.storage_key, document.name)
        if not url:
            raise HTTPException(status_code=500, detail="Could not create download link")
        return RedirectResponse(url=url, status_code=307)
    path = storage.read_local(document.storage_key)
    if path is None:
        raise HTTPException(status_code=404, detail="File is missing from storage")
    return FileResponse(
        path,
        media_type=document.content_type,
        filename=document.name,
        headers={
            "Content-Disposition": f'attachment; filename="{document.name}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    request: Request,
    ctx: CompanyContext = Depends(require_permission("documents.write")),
    db: Session = Depends(get_db),
):
    document = _document(db, ctx.company.id, document_id)
    storage.delete_file(document.storage_key)
    audit.record(
        db,
        ctx.company.id,
        ctx.user.id,
        "document.deleted",
        "document",
        document.id,
        {"name": document.name},
        client_ip(request),
    )
    db.delete(document)
    db.commit()
    return None
