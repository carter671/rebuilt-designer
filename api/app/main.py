"""FastAPI service. The geometry engine stays the only source of quantities and prices."""
import json
import os
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from design_studio import __version__ as ENGINE_VERSION
from design_studio.model import ModelError

from .auth import hash_password, make_token, verify_password
from .db import SessionLocal, engine
from .deps import current_user, get_db, owned_project
from .engine_bridge import (
    DATA_DIR,
    ROOT,
    SIGN_WORDS,
    apply_ops,
    book_for,
    contractor_view,
    export_file,
    internal_view,
    reprice_company,
    run_derive,
    share_view,
)
from .models import Base, Company, Project, User
from .seed import seed

TEMPLATES = {
    "kitchen_wall_removal.json",
    "bath.json",
    "deck.json",
    "roof.json",
    "house_ranch.json",
}


@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed(db)
    finally:
        db.close()
    yield


app = FastAPI(title="Rebuilt Designer", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ModelError)
async def _model_error(_request, exc: ModelError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


class LoginBody(BaseModel):
    email: str
    password: str


class RegisterBody(BaseModel):
    email: str
    password: str
    name: str
    company: str


class ProjectBody(BaseModel):
    model: dict


class ImportBody(BaseModel):
    model: dict | None = None
    genome: dict | None = None


class EditBody(BaseModel):
    ops: list


class SignBody(BaseModel):
    name: str
    signature: str


class MemberBody(BaseModel):
    name: str
    email: str
    password: str


class CompanyBody(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    license: str | None = None
    sample_label: str | None = None
    colors: dict | None = None
    remodel: dict | None = None
    house: dict | None = None
    items: list | None = None


def _user_out(user: User):
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "company": {"id": user.company.id, "name": user.company.name},
    }


def _ai_status():
    if os.environ.get("DS_AI_OFF", "1") == "1":
        return {
            "enabled": False,
            "note": "AI notes are off (DS_AI_OFF). Template notes are used. AI cannot change quantities or prices.",
        }
    real = []
    for key in ("DS_XAI_API_KEY", "DS_OPENAI_API_KEY", "DS_ANTHROPIC_API_KEY"):
        value = os.environ.get(key, "")
        if value and not value.startswith("placeholder"):
            real.append(key)
    return {
        "enabled": bool(real),
        "note": "Optional prose only. The notes guard rejects any number the engine did not already cite. Prices and quantities stay with the geometry engine.",
    }


@app.get("/api/health")
def health():
    return {"ok": True, "engine": ENGINE_VERSION, "ai": _ai_status()}


@app.post("/api/auth/login")
def login(body: LoginBody, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.query(User).filter(User.email == email).one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is wrong")
    return {"token": make_token(user.id), "user": _user_out(user)}


@app.post("/api/auth/register")
def register(body: RegisterBody, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="An account with that email already exists")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if not body.company.strip() or not body.name.strip():
        raise HTTPException(status_code=400, detail="Name and company are required")
    with open(os.path.join(ROOT, "samples", "pricebook.example.json"), encoding="utf-8") as handle:
        remodel = json.load(handle)
    with open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json"), encoding="utf-8") as handle:
        house = json.load(handle)
    company = Company(
        name=body.company.strip(),
        email=email,
        colors={"navy": "#243044", "sky": "#8AA0B4", "terracotta": "#A15C38"},
        sample_label="",
        remodel_book=remodel,
        house_book=house,
    )
    db.add(company)
    db.flush()
    user = User(
        company_id=company.id,
        email=email,
        name=body.name.strip(),
        password_hash=hash_password(body.password),
        role="owner",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": make_token(user.id), "user": _user_out(user)}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    return _user_out(user)


def _company_out(company: Company, role: str):
    book = company.remodel_book or {}
    house = company.house_book or {}
    items = []
    for code, item in (book.get("items") or {}).items():
        items.append({
            "code": code,
            "section": item.get("section", ""),
            "unit": item.get("unit", ""),
            "material": item.get("material", 0),
            "labor_hr": item.get("labor_hr", 0),
            "client_desc": item.get("client_desc") or code,
            "allowance": bool(item.get("allowance")),
        })
    items.sort(key=lambda row: (row["section"], row["code"]))
    return {
        "id": company.id,
        "name": company.name,
        "phone": company.phone,
        "email": company.email,
        "address": company.address,
        "license": company.license,
        "sample_label": company.sample_label,
        "colors": company.colors or {},
        "has_logo": bool(company.logo_path),
        "role": role,
        "remodel": {
            "labor_rate": book.get("labor_rate"),
            "markup": book.get("markup") or {},
            "as_of": book.get("as_of"),
            "max_age_days": book.get("max_age_days"),
        },
        "house": {
            "labor_rate": house.get("labor_rate"),
            "overhead": house.get("overhead"),
            "profit": house.get("profit"),
            "contingency": house.get("contingency"),
            "as_of": house.get("as_of"),
        },
        "items": items,
        "members": [
            {"id": member.id, "name": member.name, "email": member.email, "role": member.role}
            for member in company.users
        ],
        "ai": _ai_status(),
    }


@app.get("/api/company")
def get_company(user: User = Depends(current_user)):
    return _company_out(user.company, user.role)


@app.patch("/api/company")
def patch_company(body: CompanyBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Only the company owner can change the brand or price book")
    company = user.company
    for key in ("name", "phone", "email", "address", "license", "sample_label"):
        value = getattr(body, key)
        if value is not None:
            setattr(company, key, value)
    if body.colors is not None:
        company.colors = body.colors
        flag_modified(company, "colors")
    book = book_for(company, "kitchen")
    if body.remodel:
        if "labor_rate" in body.remodel:
            book["labor_rate"] = float(body.remodel["labor_rate"])
        if "markup" in body.remodel:
            merged = dict(book.get("markup") or {})
            for key, value in body.remodel["markup"].items():
                merged[key] = float(value)
            book["markup"] = merged
    if body.items:
        for row in body.items:
            item = (book.get("items") or {}).get(row.get("code"))
            if not item:
                continue
            if "material" in row:
                item["material"] = float(row["material"])
            if "labor_hr" in row:
                item["labor_hr"] = float(row["labor_hr"])
    company.remodel_book = book
    flag_modified(company, "remodel_book")
    house = book_for(company, "house")
    if body.house:
        for key in ("labor_rate", "overhead", "profit", "contingency"):
            if key in body.house:
                house[key] = float(body.house[key])
    company.house_book = house
    flag_modified(company, "house_book")
    db.commit()
    if body.remodel or body.house or body.items:
        reprice_company(db, company)
    return _company_out(company, user.role)


@app.post("/api/company/logo")
async def upload_logo(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Only the company owner can change the logo")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        raise HTTPException(status_code=400, detail="Logo must be a jpg or png")
    data = await file.read()
    if len(data) > 2_000_000:
        raise HTTPException(status_code=400, detail="Logo must be under 2 MB")
    folder = os.path.join(DATA_DIR, "logos")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{user.company_id}{ext}")
    with open(path, "wb") as handle:
        handle.write(data)
    user.company.logo_path = path
    db.commit()
    return {"ok": True}


@app.get("/api/company/logo")
def company_logo(user: User = Depends(current_user)):
    path = _logo_file(user.company)
    if not path:
        raise HTTPException(status_code=404, detail="No logo")
    return FileResponse(path)


@app.post("/api/company/members")
def add_member(body: MemberBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "owner":
        raise HTTPException(status_code=403, detail="Only the company owner can add people")
    email = body.email.strip().lower()
    if not body.name.strip() or "@" not in email:
        raise HTTPException(status_code=400, detail="Name and email are required")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="That email already has an account")
    member = User(
        company_id=user.company_id,
        email=email,
        name=body.name.strip(),
        password_hash=hash_password(body.password),
        role="member",
    )
    db.add(member)
    db.commit()
    return {"id": member.id, "email": member.email, "name": member.name, "role": member.role}


def _logo_file(company: Company):
    logo = company.logo_path or ""
    if not logo:
        return None
    path = logo if os.path.isabs(logo) else os.path.join(ROOT, logo)
    return path if os.path.exists(path) else None


@app.get("/api/templates")
def templates(_user: User = Depends(current_user)):
    rows = []
    labels = {
        "kitchen_wall_removal.json": ("kitchen", "Kitchen"),
        "bath.json": ("bath", "Bath"),
        "deck.json": ("deck", "Deck"),
        "roof.json": ("roof", "Roof"),
        "house_ranch.json": ("house", "Full house"),
    }
    for name, (trade, title) in labels.items():
        rows.append({"file": name, "trade": trade, "title": title})
    return rows


@app.get("/api/templates/{name}")
def template(name: str, _user: User = Depends(current_user)):
    if name not in TEMPLATES:
        raise HTTPException(status_code=404, detail="Unknown template")
    with open(os.path.join(ROOT, "samples", name), encoding="utf-8") as handle:
        return json.load(handle)


@app.get("/api/projects")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Project)
        .filter(Project.company_id == user.company_id)
        .order_by(Project.updated_at.desc())
        .all()
    )
    from .engine_bridge import project_card
    return [project_card(row) for row in rows]


def _insert_project(user, model, db):
    """Insert one new project row. Callers never update an existing row from here."""
    result = run_derive(user.company, model)
    project = Project(company_id=user.company_id, created_by=user.id, model=model)
    from .engine_bridge import apply_result
    apply_result(project, result)
    db.add(project)
    db.commit()
    db.refresh(project)
    view = contractor_view(user.company, project, result)
    db.commit()
    return view


@app.post("/api/projects")
def create_project(body: ProjectBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _insert_project(user, body.model, db)


@app.post("/api/projects/import")
def import_project(body: ImportBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create a project from a genome 0.2 file or a Designer model. Always a new row."""
    if body.genome is not None and body.model is not None:
        raise HTTPException(status_code=400, detail="Send a genome or a Designer model, not both")
    if body.genome is not None:
        from design_studio.genome_import import genome_to_project
        model, _report = genome_to_project(body.genome)
    elif body.model is not None:
        model = body.model
    else:
        raise HTTPException(status_code=400, detail="Send a genome or a Designer model")
    return _insert_project(user, model, db)


@app.get("/api/projects/{project_id}")
def get_project(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    view = contractor_view(user.company, project)
    db.commit()
    return view


@app.put("/api/projects/{project_id}")
def replace_project(project_id: int, body: ProjectBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    result = run_derive(user.company, body.model)
    project.model = body.model
    flag_modified(project, "model")
    view = contractor_view(user.company, project, result)
    db.commit()
    return view


@app.post("/api/projects/{project_id}/edit")
def edit_project(project_id: int, body: EditBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    if project.signed_at:
        raise HTTPException(status_code=409, detail="This estimate is signed and locked")
    model = apply_ops(project.model, body.ops)
    result = run_derive(user.company, model)
    project.model = model
    flag_modified(project, "model")
    view = contractor_view(user.company, project, result)
    db.commit()
    return view


@app.get("/api/projects/{project_id}/internal")
def project_internal(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    result = run_derive(user.company, project.model)
    return internal_view(result)


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    db.delete(project)
    db.commit()
    return {"ok": True}


@app.get("/api/projects/{project_id}/export/{kind}")
def export_project(project_id: int, kind: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    try:
        path, media, filename = export_file(user.company, project, kind)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return FileResponse(path, media_type=media, filename=filename)


@app.post("/api/projects/{project_id}/share")
def create_share(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = owned_project(project_id, user, db)
    project.share_token = secrets.token_urlsafe(24)
    result = run_derive(user.company, project.model)
    from .engine_bridge import apply_result
    apply_result(project, result)
    db.commit()
    return {"token": project.share_token, "path": f"/q/{project.share_token}"}


@app.get("/api/share/{token}")
def read_share(token: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.share_token == token).one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="This link is not active")
    result = run_derive(project.company, project.model)
    return share_view(project.company, project, result)


@app.get("/api/share/{token}/logo")
def share_logo(token: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.share_token == token).one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="This link is not active")
    path = _logo_file(project.company)
    if not path:
        raise HTTPException(status_code=404, detail="No logo")
    return FileResponse(path)


@app.post("/api/share/{token}/sign")
def sign_share(token: str, body: SignBody, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.share_token == token).one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="This link is not active")
    if project.signed_at:
        raise HTTPException(status_code=409, detail="This estimate is already signed")
    result = run_derive(project.company, project.model)
    if result["cq"].status != "ready":
        raise HTTPException(status_code=409, detail="This estimate is still a draft. Failing checks have to be cleared before it can be signed.")
    name = body.name.strip()
    signature = body.signature.strip()
    if len(name) < 2 or len(signature) < 2:
        raise HTTPException(status_code=400, detail="Type your name and your signature")
    if SIGN_WORDS.search(name) or SIGN_WORDS.search(signature):
        raise HTTPException(status_code=400, detail="Sign with your name")
    from .models import utcnow
    from .engine_bridge import apply_result
    project.signed_name = name
    project.signed_text = signature
    project.signed_at = utcnow()
    apply_result(project, result)
    db.commit()
    return share_view(project.company, project, result)
