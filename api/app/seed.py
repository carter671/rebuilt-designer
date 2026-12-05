"""Demo company and the five sample projects. Idempotent."""
import json
import os

from .auth import hash_password
from .engine_bridge import ROOT, apply_result, run_derive
from .models import Company, Project, User

DEMO_EMAIL = "joel@joels.example"
DEMO_PASSWORD = "demo1234"

SAMPLES = (
    "kitchen_wall_removal.json",
    "bath.json",
    "deck.json",
    "roof.json",
    "house_ranch.json",
    "111-e-hocking-asbuilt.json",
)


def _load(name):
    with open(os.path.join(ROOT, "samples", name), encoding="utf-8") as handle:
        return json.load(handle)


def seed(db):
    if db.query(Company).first():
        return
    brand = _load("contractor.sample.json")
    company = Company(
        name=brand["name"],
        phone=brand.get("phone", ""),
        email=brand.get("email", ""),
        address=brand.get("address", ""),
        license=brand.get("license", ""),
        sample_label=brand.get("sample_label", ""),
        colors=brand.get("colors") or {},
        logo_path=brand.get("logo") or "",
        remodel_book=_load("pricebook.example.json"),
        house_book=_load("pricebook.house.EXAMPLE.json"),
    )
    db.add(company)
    db.flush()
    user = User(
        company_id=company.id,
        email=DEMO_EMAIL,
        name="Joel",
        password_hash=hash_password(DEMO_PASSWORD),
        role="owner",
    )
    db.add(user)
    db.flush()
    for filename in SAMPLES:
        model = _load(filename)
        result = run_derive(company, model)
        project = Project(
            company_id=company.id,
            created_by=user.id,
            model=model,
        )
        apply_result(project, result)
        db.add(project)
    db.commit()
