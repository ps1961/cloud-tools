import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from gateway.config import Settings
from gateway.main import create_app
from gateway.legal import VERSION
from gateway import billing


@pytest.fixture
def shop(tmp_path):
    cfg = Settings(_env_file=None, admin_token="test", anthropic_api_key="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/pay.db", redis_url=None,
        portal_models=["sample"], rk_mode="test", rk_login="shop",
        rk_test_password1="a1", rk_test_password2="a2", rk_send_receipt=True,
        rk_live_password1="b1", rk_live_password2="b2")
    with TestClient(create_app(cfg), headers={"x-cloud-client":"portal"}) as c:
        assert c.post("/portal/auth", json={"email":"user@example.test","pass":"testpass123","register":True}).is_success
        yield c,cfg


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest().upper()


def notify(c,n,key="a2",amount="1990.000000"):
    return c.post("/payments/robokassa/result", data={"OutSum":amount,"InvId":n,
        "SignatureValue":sha(f"{amount}:{n}:{key}")})


def checkout(c):
    return c.post("/portal/checkout",json={"plan":1,"agreement":VERSION})


def test_testmode(shop):
    c,cfg=shop
    assert "/offer" in c.get("/").text
    for route in ["/offer","/contacts","/privacy","/refund"]:
        assert "Проект документа" in c.get(route).text
    assert c.post("/portal/checkout",json={"plan":1}).status_code==400
    f=checkout(c).json()["fields"]
    n=f["InvId"]
    assert checkout(c).json()["fields"]==f
    assert f["IsTest"]=="1"
    assert f["SignatureValue"].upper()==sha(f"shop:1990.00:{n}:{f['Receipt']}:a1")
    assert notify(c,n,"bad").status_code==403
    assert notify(c,n,amount="10").status_code==400
    assert notify(c,n).text=="OK"+n
    assert c.post("/portal/orders").json()[0]["state"]=="test"
    assert not c.post("/portal/me").json()["active"]
    assert c.get("/admin/payments").status_code==401


def test_live(shop,monkeypatch):
    c,cfg=shop
    cfg.rk_mode="live"
    assert checkout(c).status_code==503
    cfg.rk_live_approved=True
    assert checkout(c).status_code==503
    monkeypatch.setattr(billing,"approved",lambda cfg: True)
    cfg.rk_send_receipt=False
    f=checkout(c).json()["fields"]
    assert "IsTest" not in f and "Receipt" not in f
    n=f["InvId"]
    assert notify(c,n).status_code==403
    assert c.get("/payments/robokassa/success",follow_redirects=False).status_code==303
    assert not c.post("/portal/me").json()["active"]
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _:notify(c,n,"b2").text,range(2)))==["OK"+n]*2
    me=c.post("/portal/me").json()
    assert me["active"]
    assert notify(c,n,"b2").text=="OK"+n
    assert c.post("/portal/me").json()["expires"]==me["expires"]
    assert c.post("/portal/orders").json()[0]["state"]=="paid"
    n=checkout(c).json()["fields"]["InvId"]
    cfg.rk_mode="off"
    assert notify(c,n,"b2").text=="OK"+n
    assert c.get("/admin/payments?review=true",headers={"x-admin-token":"test"}).json()[0]["state"]=="review"
