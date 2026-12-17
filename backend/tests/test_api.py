"""The API: allowlist, per-viewer sharing, visit log, check-ins, settings, MCP surface."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.dependencies import local_today
from app.models import Share, User
from tests.conftest import OWNER

VIEWER = "viewer@example.com"


async def _share(db, owner, email=VIEWER, **perms):
    share = Share(owner_id=owner.id, email=email, **perms)
    db.add(share)
    await db.flush()
    return share


async def test_health_and_auth_config(client_for):
    c = await client_for(None)
    assert (await c.get("/api/health")).json() == {"status": "ok"}
    assert (await c.get("/api/auth/config")).json() == {"google_configured": False}
    assert (await c.get("/api/overview")).status_code == 401


async def test_owner_sees_everything(client_for, seeded):
    c = await client_for(OWNER)
    me = (await c.get("/api/auth/me")).json()
    assert me["is_owner"] and me["access"][0]["is_self"]
    ov = (await c.get("/api/overview")).json()
    assert ov["physical"]["coverage"] > 0 and ov["mental"]["coverage"] > 0
    assert len(ov["history"]) == 90 and "physical_avg7" in ov["history"][-1]
    phys = (await c.get("/api/physical")).json()
    assert phys["components"] and phys["series"]["resting_hr"]
    mental = (await c.get("/api/mental")).json()
    assert mental["mood_logged"] and mental["components"]
    day = (await c.get(f"/api/day/{ov['history'][-1]['day']}")).json()
    assert day["metrics"] and day["score"]["scores"]["physical"]["components"]


async def test_stranger_is_refused(client_for, seeded):
    c = await client_for("stranger@example.com")
    assert (await c.get("/api/overview")).status_code == 403
    assert (await c.get("/api/auth/me")).status_code == 403


async def test_viewer_sees_only_what_is_switched_on_and_visits_are_logged(db, client_for, seeded):
    owner = seeded[0]
    await _share(db, owner, physical_score=True)
    v = await client_for(VIEWER)
    me = (await v.get("/api/auth/me")).json()
    assert not me["is_owner"] and me["access"][0]["owner_id"] == str(owner.id)
    ov = (await v.get("/api/overview")).json()
    assert ov["physical"] is not None and ov["mental"] is None and ov["summary"] is None
    assert "mental" not in ov["history"][-1]
    assert (await v.get("/api/physical")).status_code == 403
    assert (await v.get("/api/mental")).status_code == 403
    day = (await v.get(f"/api/day/{ov['history'][-1]['day']}")).json()
    assert day["metrics"] == [] and "components" not in day["score"]["scores"]["physical"]
    assert "mental" not in day["score"]["scores"]
    # The owner's People page shows the visits; viewers can't open it.
    assert (await v.get("/api/people")).status_code == 403
    o = await client_for(OWNER)
    pages = [x["page"] for x in (await o.get("/api/people/visits")).json()["visits"]]
    assert "home" in pages and "physical" not in pages  # refused pages are not visits


async def test_viewer_with_mental_details_never_gets_ai_evidence(db, client_for, seeded):
    owner = seeded[0]
    await _share(db, owner, mental_details=True)
    v = await client_for(VIEWER)
    m = (await v.get("/api/mental")).json()
    assert m["ai_ratings"] == []
    assert "speech_lines" not in m["series"] and "named_place_hours" not in m["series"]
    for comp in m["components"]:
        assert all(not i["key"].startswith(("ai_", "tidiness", "places")) for i in comp["inputs"])


async def test_removing_or_expiring_a_share_ends_access(db, client_for, seeded):
    owner = seeded[0]
    share = await _share(db, owner, physical_score=True)
    v = await client_for(VIEWER)
    assert (await v.get("/api/overview")).status_code == 200
    o = await client_for(OWNER)
    r = await o.patch(f"/api/people/{share.id}", json={"expires_on": (local_today() - timedelta(days=1)).isoformat()})
    assert r.json()["expired"]
    assert (await v.get("/api/overview")).status_code in (401, 403)
    assert (await o.delete(f"/api/people/{share.id}")).status_code == 204
    viewer = await db.scalar(select(User).where(User.email == VIEWER))
    assert viewer.session_version >= 1


async def test_people_add_and_validate(client_for, seeded):
    o = await client_for(OWNER)
    r = await o.post("/api/people", json={"email": "New.Person@Example.com", "physical_score": True})
    assert r.status_code == 201 and r.json()["email"] == "new.person@example.com"
    assert (await o.post("/api/people", json={"email": "new.person@example.com"})).status_code == 409
    assert (await o.post("/api/people", json={"email": OWNER})).status_code == 422
    assert len((await o.get("/api/people")).json()["people"]) == 1


async def test_who5_checkin(client_for, seeded):
    o = await client_for(OWNER)
    info = (await o.get("/api/checkins")).json()
    assert len(info["who5"]["items"]) == 5 and len(info["who5"]["scale"]) == 6
    r = await o.post("/api/checkins", json={"answers": [5, 4, 3, 2, 1]})
    assert r.status_code == 201 and r.json()["score"] == 60
    assert (await o.post("/api/checkins", json={"answers": [6, 0, 0, 0, 0]})).status_code == 422
    assert (await o.post("/api/checkins", json={"answers": [1, 1]})).status_code == 422


async def test_settings_versions_and_proposals(db, client_for, seeded):
    owner = seeded[0]
    o = await client_for(OWNER)
    cfg = (await o.get("/api/settings/config")).json()
    assert cfg["active"]["version"] == 1 and cfg["active"]["created_by"] == "default"
    new = cfg["active"]["config"]
    new["scores"][0]["components"][0]["weight"] = 30
    r = await o.post(
        "/api/settings/config", json={"config": new, "note": "Weigh body composition more", "recompute": True}
    )
    assert r.status_code == 201 and r.json()["version"] == 2 and r.json()["recomputed_days"] > 0
    bad = dict(new, ai_adjust_limit=99)
    assert (await o.post("/api/settings/config", json={"config": bad, "note": "too much"})).status_code == 422
    ov = (await o.get("/api/overview")).json()
    assert ov["history"][-1]["config_version"] == 2

    from app.services import configs

    prop = await configs.propose(db, owner.id, new, "Proposed by a test")
    cfg = (await o.get("/api/settings/config")).json()
    assert [p["version"] for p in cfg["proposals"]] == [prop.version]
    assert (await o.post(f"/api/settings/proposals/{prop.version}/accept")).json()["status"] == "active"
    v = await client_for(VIEWER)
    assert (await v.get("/api/settings/config")).status_code == 403


async def test_method_hides_owner_targets_from_viewers(db, client_for, seeded):
    owner = seeded[0]
    from app.services import configs

    cfg = (await configs.active_config(db, owner.id)).config
    cfg["scores"][0]["components"][0]["inputs"][1]["score"]["target"] = 175
    await configs.save_new_version(db, owner.id, cfg, "set a target")
    o = await client_for(OWNER)
    target = (await o.get("/api/method")).json()["config"]["scores"][0]["components"][0]["inputs"][1]["score"]["target"]
    assert target == 175
    await _share(db, owner, physical_score=True)
    v = await client_for(VIEWER)
    m = (await v.get("/api/method")).json()
    assert m["config"]["scores"][0]["components"][0]["inputs"][1]["score"]["target"] is None and m["note"] == ""


async def test_mcp_is_mounted_and_owner_only(client_for):
    from app.mcp.server import is_allowed

    c = await client_for(None)
    meta = await c.get("/.well-known/oauth-protected-resource/mcp")
    assert meta.status_code == 200 and meta.json()["resource"].endswith("/mcp")
    assert (await c.post("/mcp", json={})).status_code == 401
    assert is_allowed(OWNER) and is_allowed("second.owner@example.com")
    assert not is_allowed(VIEWER)
