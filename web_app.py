"""Serve the invoice demo and its PDF extraction endpoint."""

from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import compare_digest
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ValidationError
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from invoice_report import make_pdf_report

ROOT = Path(__file__).resolve().parent
MAX_PDF_BYTES = 5 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024
PROCESSING_TIMEOUT = 10
DEMOS = {1: "demo-invoice.pdf", 2: "unseen-layout.pdf"}
basic_auth = HTTPBasic(auto_error=False, realm="Invoice demo")


def require_login(credentials: HTTPBasicCredentials | None = Depends(basic_auth)):
    username = os.getenv("INVOICE_DEMO_USERNAME")
    password = os.getenv("INVOICE_DEMO_PASSWORD")
    if not username or not password:
        raise HTTPException(503, "Set the demo username and password on the server.")
    if credentials:
        username_matches = compare_digest(
            sha256(credentials.username.encode()).digest(), sha256(username.encode()).digest(),
        )
        password_matches = compare_digest(
            sha256(credentials.password.encode()).digest(), sha256(password.encode()).digest(),
        )
        if username_matches and password_matches:
            return
    raise HTTPException(401, "Sign in to use the invoice demo.", headers={
        "WWW-Authenticate": 'Basic realm="Invoice demo"',
    })


app = FastAPI(
    title="Invoice Extractor", dependencies=[Depends(require_login)],
    openapi_url=None, docs_url=None, redoc_url=None,
)


@app.middleware("http")
async def disable_caching(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class Invoice(BaseModel):
    vendor_name: str | None
    invoice_number: str | None
    invoice_date: str | None
    currency: str | None
    total_amount_due: str | None


class Report(BaseModel):
    filename: str
    fields: Invoice


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "web/index.html", media_type="text/html")


@app.get("/assets/demo.js", include_in_schema=False)
def script():
    return FileResponse(ROOT / "web/demo.js", media_type="text/javascript")


@app.get("/sample.pdf", include_in_schema=False)
def sample():
    return FileResponse(ROOT / "samples" / DEMOS[1], media_type="application/pdf")


@app.get("/api/demos")
def list_demos():
    return [{"id": number, "filename": filename} for number, filename in DEMOS.items()]


@app.post("/api/demos/{id}/extract", response_model=Invoice)
def extract_demo(id: int):
    filename = DEMOS.get(id)
    if filename is None:
        raise HTTPException(404, "Unknown demo. Choose demo 1 or demo 2.")
    with (ROOT / "samples" / filename).open("rb") as source:
        return process_pdf(source)


@app.post("/api/download/{format}")
async def download(format: str, request: Request):
    if format not in {"json", "pdf"}:
        raise HTTPException(404, "Choose JSON or PDF.")
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send the extraction result as JSON.")
    try:
        body = await read_body(request, MAX_PDF_BYTES + MULTIPART_OVERHEAD_BYTES)
        result = Report.model_validate_json(b"".join(body))
    except ValidationError as error:
        raise HTTPException(422, "Provide the source filename and all five invoice fields.") from error

    fields = result.fields.model_dump()
    if format == "json":
        content = json.dumps(fields, indent=2, ensure_ascii=False) + "\n"
        media_type = "application/json"
    else:
        content = await run_in_threadpool(make_pdf_report, result.filename, fields)
        media_type = "application/pdf"
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="invoice-result.{format}"',
    })


async def read_body(request: Request, limit: int) -> list[bytes]:
    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, "Request exceeds the size limit (5 MiB for a PDF upload).")
        if chunk:
            chunks.append(chunk)
    return chunks


async def read_upload_body(request: Request):
    for chunk in await read_body(request, MAX_PDF_BYTES + MULTIPART_OVERHEAD_BYTES):
        yield chunk
    yield b""


def run_extractor(pdf: Path) -> dict[str, str | None]:
    command = [sys.executable, "-B", str(ROOT / "extract_invoice.py"), "--require-text", pdf.name]
    with subprocess.Popen(
        command, cwd=pdf.parent, start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as process:
        try:
            status = process.wait(timeout=PROCESSING_TIMEOUT)
        except subprocess.TimeoutExpired:
            # Terminate both the CLI and any Ghostscript process it started.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
        if status:
            raise subprocess.CalledProcessError(status, command)
    return json.loads((pdf.parent / "output/invoice.json").read_text(encoding="utf-8"))


def process_pdf(source) -> dict[str, str | None]:
    with TemporaryDirectory(prefix="invoice-upload-") as directory:
        pdf = Path(directory) / "invoice.pdf"
        with pdf.open("wb") as destination:
            shutil.copyfileobj(source, destination)
        try:
            return run_extractor(pdf)
        except subprocess.TimeoutExpired as error:
            raise HTTPException(504, "PDF extraction took too long.") from error
        except (subprocess.CalledProcessError, ValueError) as error:
            raise HTTPException(
                422, "The PDF could not be read. Use an unlocked PDF with selectable text.",
            ) from error


@app.post(
    "/api/extract",
    response_model=Invoice,
    openapi_extra={"requestBody": {"required": True, "content": {
        "multipart/form-data": {"schema": {
            "type": "object",
            "required": ["file"],
            "properties": {"file": {"type": "string", "format": "binary"}},
        }},
    }}},
)
async def extract(request: Request):
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "multipart/form-data":
        raise HTTPException(415, "Upload one PDF using the multipart field 'file'.")

    try:
        form = await MultiPartParser(
            request.headers, read_upload_body(request), max_files=1, max_fields=0,
        ).parse()
    except (MultiPartException, MultipartParseError) as error:
        raise HTTPException(400, "Upload exactly one PDF in the field 'file'.") from error

    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile) or not upload.filename:
            raise HTTPException(400, "Upload exactly one PDF in the field 'file'.")
        if upload.size is None or upload.size > MAX_PDF_BYTES:
            raise HTTPException(413, "The PDF must be 5 MiB or smaller.")
        if await upload.read(5) != b"%PDF-":
            raise HTTPException(415, "The uploaded file must be a PDF.")
        await upload.seek(0)
        return await run_in_threadpool(process_pdf, upload.file)
    finally:
        await form.close()
