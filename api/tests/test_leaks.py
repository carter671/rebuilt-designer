"""Internal costs stay off every client PDF and every share link.

Ports the engine leak check onto the HTTP API, including a planted leak so a
regression in the detector itself still fails this file.
"""
import json
import os

import pdfplumber

from design_studio.pricing import leak_check
from design_studio.quotes_pdf import client_text
from api.app.engine_bridge import run_derive
from api.app.safety import find_forbidden_keys


def _pdf_text(content: bytes) -> str:
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.write(fd, content)
    os.close(fd)
    try:
        with pdfplumber.open(path) as pdf:
            return "\n".join((page.extract_text() or "") for page in pdf.pages)
    finally:
        os.remove(path)


def test_detector_still_catches_a_planted_leak(client, auth):
    model = client.get("/api/templates/kitchen_wall_removal.json", headers=auth).json()
    from api.app.db import SessionLocal
    from api.app.models import Company
    db = SessionLocal()
    company = db.query(Company).filter(Company.name == "Joel's Honduran Renovations").one()
    result = run_derive(company, model)
    db.close()
    clean = "\n".join(client_text(result))
    assert leak_check(result["iq"], clean, result["cq"]) == []
    planted = clean + f"\nOur cost ${result['iq']['lines'][0].cost:,.2f}"
    assert leak_check(result["iq"], planted, result["cq"])


def test_client_pdfs_and_share_are_clean(client, auth):
    projects = client.get("/api/projects", headers=auth).json()
    for trade in ("kitchen", "bath", "deck", "roof", "house"):
        row = next(item for item in projects if item["trade"] == trade and not item["name"].startswith("API"))
        internal = client.get(f"/api/projects/{row['id']}/internal", headers=auth)
        assert internal.status_code == 200
        inn = internal.json()
        pdf = client.get(f"/api/projects/{row['id']}/export/client", headers=auth)
        assert pdf.status_code == 200, pdf.text[:300]
        text = _pdf_text(pdf.content)
        from api.app.db import SessionLocal
        from api.app.models import Project
        db = SessionLocal()
        project = db.get(Project, row["id"])
        result = run_derive(project.company, project.model)
        db.close()
        assert leak_check(result["iq"], text, result["cq"]) == [], trade
        assert "DO NOT SEND" not in text
        assert "labor rate" not in text.lower()
        share = client.post(f"/api/projects/{row['id']}/share", headers=auth)
        assert share.status_code == 200, share.text
        token = share.json()["token"]
        public = client.get(f"/api/share/{token}")
        assert public.status_code == 200
        body = public.json()
        assert find_forbidden_keys(body) == [], (trade, find_forbidden_keys(body))
        dumped = json.dumps(body)
        for line in inn["lines"]:
            for value in (line["cost"], line["material_unit"], line["labor_rate"]):
                if not value or value < 50:
                    continue
                token_s = f"{value:,.2f}"
                assert token_s not in dumped, (trade, line["code"], token_s)
                assert token_s not in text, (trade, line["code"], token_s)
        assert client.get(f"/api/projects/{row['id']}/internal").status_code == 401
        assert client.get(f"/api/projects/{row['id']}/export/internal").status_code == 401


def test_draft_cannot_be_signed_and_ready_quote_can(client, auth):
    clash = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "tests", "fixture_bath_door_clash.json")))
    clash["project"]["name"] = "Door clash bath"
    created = client.post("/api/projects", headers=auth, json={"model": clash})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["held"] is True
    assert body["summary"]["fail"] >= 1
    assert body["quote"]["ready"] is False
    token = client.post(f"/api/projects/{body['project']['id']}/share", headers=auth).json()["token"]
    blocked = client.post(f"/api/share/{token}/sign", json={"name": "Ada Client", "signature": "Ada Client"})
    assert blocked.status_code == 409

    model = client.get("/api/templates/roof.json", headers=auth).json()
    model["project"]["name"] = "Signable roof"
    model["project"]["client"] = "Sign Client"
    model["project"]["address"] = "8 Test Ct, Columbus, OH (example)"
    roof = client.post("/api/projects", headers=auth, json={"model": model})
    assert roof.status_code == 200, roof.text
    assert roof.json()["quote"]["ready"] is True, roof.json()["quote"]["status"]
    roof_id = roof.json()["project"]["id"]
    share = client.post(f"/api/projects/{roof_id}/share", headers=auth).json()
    signed = client.post(f"/api/share/{share['token']}/sign", json={"name": "Ada Client", "signature": "Ada Client"})
    assert signed.status_code == 200, signed.text
    assert signed.json()["signature"]["name"] == "Ada Client"
    assert signed.json()["signature"]["signed_at"]
    assert find_forbidden_keys(signed.json()) == []
    pdf = client.get(f"/api/projects/{roof_id}/export/client", headers=auth)
    text = _pdf_text(pdf.content)
    assert "ACCEPTANCE OF ESTIMATE" in text
    assert "Ada Client" in text
    assert "DO NOT SEND" not in text
    locked = client.post(
        f"/api/projects/{roof_id}/edit",
        headers=auth,
        json={"ops": [{"op": "set_roof", "length": 600}]},
    )
    assert locked.status_code == 409
