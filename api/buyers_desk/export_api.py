"""The agency's own data as a download (P2)."""
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from buyers_desk.backup import export_document
from buyers_desk.engagements import Conn

router = APIRouter(prefix="/api/v1", tags=["export"])


@router.get("/export", response_class=JSONResponse)
def export(request: Request, conn: Conn) -> JSONResponse:
    """Every record the agency holds, as one JSON document. Taking an export changes nothing."""
    document = export_document(conn, request.app.state.settings.agency_id)
    return JSONResponse(document, headers={"Content-Disposition": f'attachment; filename="buyers-desk-export-{date.today().isoformat()}.json"'})
