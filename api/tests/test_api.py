"""API flows: accounts, a kitchen edit, exports, and a second company."""


def test_demo_company_and_samples(client, auth):
    me = client.get("/api/auth/me", headers=auth)
    assert me.status_code == 200
    assert me.json()["company"]["name"] == "Joel's Honduran Renovations"
    company = client.get("/api/company", headers=auth).json()
    assert company["license"] == "License # SAMPLE"
    assert company["remodel"]["labor_rate"] == 65
    assert company["house"]["overhead"] == 0.1
    assert any(item["code"] == "CABBASE" for item in company["items"])
    projects = client.get("/api/projects", headers=auth).json()
    trades = {row["trade"] for row in projects}
    assert trades == {"kitchen", "bath", "deck", "roof", "house"}
    for row in projects:
        assert "cost" not in row
        assert "markup" not in row
        assert row["client_total"] > 0


def test_create_kitchen_edit_wall_updates_quote(client, auth):
    model = client.get("/api/templates/kitchen_wall_removal.json", headers=auth).json()
    model["project"]["name"] = "API kitchen wall move"
    model["project"]["client"] = "API Client"
    model["project"]["address"] = "9 Test St, Columbus, OH 43201 (example)"
    created = client.post("/api/projects", headers=auth, json={"model": model})
    assert created.status_code == 200, created.text
    body = created.json()
    project_id = body["project"]["id"]
    before = body["quote"]["total"]
    width = next(room["w"] for room in body["geometry"]["rooms"] if room["id"] == "K")
    edited = client.post(
        f"/api/projects/{project_id}/edit",
        headers=auth,
        json={"ops": [{"op": "set_room_dim", "room": "K", "key": "w", "inches": width + 24}]},
    )
    assert edited.status_code == 200, edited.text
    after = edited.json()
    assert after["quote"]["total"] > before
    assert after["project"]["client_total"] == after["quote"]["total"]
    demo = next(row for row in after["takeoff"] if row["code"] == "DEMOKIT")
    assert demo["qty"] > 0
    internal = client.get(f"/api/projects/{project_id}/internal", headers=auth)
    assert internal.status_code == 200
    assert internal.json()["banner"].startswith("INTERNAL")
    assert abs(internal.json()["price"] - after["quote"]["total"]) <= 1
    assert "DO NOT SEND" in internal.json()["banner"] or "do not send" in internal.json()["banner"].lower()


def test_exports(client, auth):
    projects = client.get("/api/projects", headers=auth).json()
    kitchen = next(row for row in projects if row["trade"] == "kitchen" and row["name"].startswith("Kitchen"))
    for kind, magic in (
        ("drawings", b"%PDF"),
        ("takeoff-pdf", b"%PDF"),
        ("takeoff-csv", b"code"),
        ("internal", b"%PDF"),
        ("client", b"%PDF"),
        ("scopes", b"%PDF"),
        ("glb", b"glTF"),
        ("elements-csv", b"id"),
    ):
        response = client.get(f"/api/projects/{kitchen['id']}/export/{kind}", headers=auth)
        assert response.status_code == 200, (kind, response.text[:200])
        assert response.content[:4] == magic[:4] or response.content.startswith(magic)


def test_second_company_cannot_see_jobs(client, auth):
    registered = client.post("/api/auth/register", json={
        "email": "ada@other.example",
        "password": "other-pass",
        "name": "Ada",
        "company": "Other Remodeling",
    })
    assert registered.status_code == 200, registered.text
    token = {"Authorization": "Bearer " + registered.json()["token"]}
    assert client.get("/api/projects", headers=token).json() == []
    foreign = client.get("/api/projects", headers=auth).json()[0]["id"]
    assert client.get(f"/api/projects/{foreign}", headers=token).status_code == 404
    assert client.get(f"/api/projects/{foreign}/internal", headers=token).status_code == 404
    member = client.post("/api/company/members", headers=token, json={
        "name": "Sam", "email": "sam@other.example", "password": "member-pass",
    })
    assert member.status_code == 200
    denied = client.patch("/api/company", headers={"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "sam@other.example", "password": "member-pass"}).json()["token"]}, json={"name": "Hijack"})
    assert denied.status_code == 403


def test_bad_edit_is_refused(client, auth):
    model = client.get("/api/templates/deck.json", headers=auth).json()
    model["project"]["name"] = "API deck"
    model["project"]["client"] = "API Client"
    model["project"]["address"] = "4 Test Rd, Columbus, OH (example)"
    created = client.post("/api/projects", headers=auth, json={"model": model}).json()
    project_id = created["project"]["id"]
    refused = client.post(
        f"/api/projects/{project_id}/edit",
        headers=auth,
        json={"ops": [{"op": "set_room_dim", "room": "NOPE", "key": "w", "inches": 144}]},
    )
    assert refused.status_code == 422
    still = client.get(f"/api/projects/{project_id}", headers=auth).json()
    assert still["geometry"]["deck"]["width"] == created["geometry"]["deck"]["width"]


def test_import_genome_creates_a_new_project_and_leaves_the_others(client, auth):
    from tests.test_genome_import import tiny_genome

    before = client.get("/api/projects", headers=auth).json()
    before_ids = {row["id"] for row in before}
    hocking = next(row for row in before if row["name"] == "111 E Hocking as-built Dec 4")
    kitchen = next(row for row in before if row["trade"] == "kitchen")
    both = client.post("/api/projects/import", headers=auth, json={"genome": tiny_genome(), "model": {"trade": "house"}})
    assert both.status_code == 400
    created = client.post("/api/projects/import", headers=auth, json={"genome": tiny_genome()})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["project"]["id"] not in before_ids
    assert {item["id"] for item in body["geometry"]["stories"]} == {"1F", "2F"}
    assert {room["story"] for room in body["geometry"]["rooms"]} == {"1F", "2F"}
    again = client.post("/api/projects/import", headers=auth, json={"genome": tiny_genome()})
    assert again.status_code == 200
    assert again.json()["project"]["id"] != body["project"]["id"]
    saved = client.get(f"/api/projects/{hocking['id']}", headers=auth).json()
    assert saved["project"]["name"] == "111 E Hocking as-built Dec 4"
    assert {item["id"] for item in saved["geometry"]["stories"]} == {"BSM", "1F", "2F"}
    names = {room["name"] for room in saved["geometry"]["rooms"]}
    assert "Green parlor" in names and "Master bedroom" in names
    untouched = client.get(f"/api/projects/{kitchen['id']}", headers=auth).json()
    assert untouched["project"]["trade"] == "kitchen"
    assert untouched["geometry"]["stories"] == []
