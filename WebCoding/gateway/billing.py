"""One-off payments. Only signed server callbacks can settle an invoice."""
import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
from decimal import Decimal
from urllib.parse import parse_qsl, quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy import BigInteger, ForeignKey, select
from sqlalchemy.orm import Mapped, mapped_column

from .admin import admin_auth
from .db import Base, utcnow
from .portal import User, PLANS, activate, current, guard, lock, fail
from .legal import approved, VERSION

router = APIRouter()


class Invoice(Base):
    __tablename__ = "rk_invoices"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    uid: Mapped[int] = mapped_column(ForeignKey("portal_users.id"),index=True)
    plan: Mapped[int]
    kopecks: Mapped[int]
    mode: Mapped[str]
    merchant: Mapped[str]
    agreement: Mapped[str]
    state: Mapped[str] = mapped_column(default="created")
    created: Mapped[dt.datetime] = mapped_column(default=utcnow)
    paid: Mapped[dt.datetime | None]
    prior_plan: Mapped[int]
    prior_expiry: Mapped[dt.datetime | None]
    receipt: Mapped[bool]


def passwords(cfg,mode):
    if mode=="test":
        return cfg.rk_test_password1,cfg.rk_test_password2
    return cfg.rk_live_password1,cfg.rk_live_password2


def ready(cfg):
    mode=cfg.rk_mode
    if mode not in ("test","live") or not cfg.rk_login.strip():
        return False
    a,b=passwords(cfg,mode)
    if not a or not b or a==b or (set(passwords(cfg,'test')) & set(passwords(cfg,'live')))-{''}:
        return False
    return mode=="test" or (approved(cfg) and cfg.rk_live_approved and bool(cfg.portal_models))


def digest(*values):
    return hashlib.sha256(":".join(values).encode()).hexdigest()


def form(cfg,inv,email):
    n=str(inv.id)
    amount=f"{inv.kopecks//100}.{inv.kopecks%100:02d}"
    title=f"WebCoding тариф {PLANS[inv.plan][0]} на 30 дней"
    data=dict(MerchantLogin=inv.merchant,OutSum=amount,InvId=n,Description=title,
              Email=email,Culture="ru",Encoding="utf-8")
    fields=[inv.merchant,amount,n]
    if inv.receipt:
        item=dict(name=title,quantity=1,sum=inv.kopecks//100,tax="none",
                  payment_method="full_payment",payment_object="service")
        data["Receipt"]=quote(json.dumps({"items":[item]},ensure_ascii=False,separators=(",",":")),safe="")
        fields.append(data["Receipt"])
    if inv.mode=="test":
        data["IsTest"]="1"
    data["SignatureValue"]=digest(*fields,passwords(cfg,inv.mode)[0])
    return {"fields":data}


async def begin(s,u,body,cfg):
    if not ready(cfg):
        fail(503,"Приём платежей временно недоступен")
    if body.agreement!=VERSION:
        fail(400,"Ознакомьтесь с условиями оферты")
    if u.pending is not None:
        fail(409,"Сначала завершите предыдущую заявку через поддержку")
    query=select(Invoice).where(Invoice.uid==u.id,Invoice.mode==cfg.rk_mode,
        Invoice.merchant==cfg.rk_login,Invoice.state=="created",
        Invoice.created>utcnow()-dt.timedelta(minutes=30)).order_by(Invoice.created.desc())
    prev=await s.scalar(query)
    if prev:
        if prev.plan!=body.plan or prev.agreement!=VERSION or prev.kopecks!=PLANS[body.plan][1]*100:
            fail(409,"Есть незавершённый счёт. Проверьте раздел «Подписка» или повторите через 30 минут.")
        return form(cfg,prev,u.email)
    inv=Invoice(id=secrets.randbelow(900000000000000)+100000000000000,uid=u.id,
        plan=body.plan,kopecks=PLANS[body.plan][1]*100,mode=cfg.rk_mode,merchant=cfg.rk_login,
        agreement=VERSION,prior_plan=u.plan,prior_expiry=u.expires,receipt=cfg.rk_send_receipt)
    s.add(inv)
    await s.flush()
    return form(cfg,inv,u.email)


def details(row):
    return dict(number=str(row.id),tariff=PLANS[row.plan][0],amount=row.kopecks//100,
                state=row.state,mode=row.mode,date=row.created.isoformat()+"Z")


@router.post("/portal/orders",dependencies=[Depends(guard)])
async def orders(request: Request,uid:int=Depends(current)):
    async with request.app.state.db.session() as s:
        rows=await s.scalars(select(Invoice).where(Invoice.uid==uid).order_by(Invoice.created.desc()).limit(30))
        return [details(r) for r in rows]


@router.get("/portal/admin/payments",dependencies=[Depends(guard),Depends(admin_auth)])
@router.get("/admin/payments",dependencies=[Depends(admin_auth)])
async def payments(request:Request,review:bool=False):
    async with request.app.state.db.session() as s:
        q=select(Invoice,User.email).join(User,Invoice.uid==User.id)
        if review:
            q=q.where(Invoice.state=="review")
        return [dict(**details(r),email=email) for r,email in await s.execute(q.order_by(Invoice.created.desc()).limit(100))]


@router.post("/payments/robokassa/result")
async def result(request:Request):
    st=request.app.state
    cfg=st.settings
    if st.sandbox or request.headers.get("content-type","").split(";")[0].strip().lower()!="application/x-www-form-urlencoded":
        fail(400,"Неверный формат")
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>65536:
            fail(413,"Слишком большой запрос")
        raw.extend(chunk)
    try:
        pairs=parse_qsl(raw.decode(),keep_blank_values=True,max_num_fields=100)
    except ValueError:
        fail(400,"Неверный формат")
    params={k.lower():v for k,v in pairs}
    if len(params)!=len(pairs) or any(k.startswith("shp_") for k in params):
        fail(400,"Некорректные поля")
    n,amount,sig=[params.get(k,"") for k in ("invid","outsum","signaturevalue")]
    if not (re.fullmatch("[1-9][0-9]{0,15}",n) and re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,8})?",amount)
            and re.fullmatch("[0-9a-fA-F]{64}",sig)):
        fail(400,"Неверный формат суммы, номера или подписи")
    async with st.db.session() as s:
        inv=await s.get(Invoice,int(n))
        if not inv or inv.merchant!=cfg.rk_login:
            fail(400,"Неизвестный счёт")
        mode,uid=inv.mode,inv.uid
        secret=passwords(cfg,mode)[1]
        if not secret or not hmac.compare_digest(sig.lower(),digest(amount,n,secret)):
            fail(403,"Неверная подпись")
        if Decimal(amount)*100!=inv.kopecks or (mode=="live" and params.get("istest")=="1"):
            fail(400,"Проверьте сумму или режим")
    # Same lock order as checkout, including concurrent callbacks on different workers.
    async with st.db.session.begin() as s:
        u=await lock(s,uid)
        inv=await s.get(Invoice,int(n))
        if inv.state=="created":
            inv.paid=utcnow()
            if mode=="test":
                inv.state="test"
            elif (cfg.rk_mode!="live" or not ready(cfg) or u.pending is not None
                  or inv.prior_plan!=u.plan or inv.prior_expiry!=u.expires
                  or (inv.plan==0 and u.plan>=0)):
                inv.state="review"
            else:
                u.pending=inv.plan
                await activate(s,u)
                inv.state="paid"
    st.keys.invalidate()
    return PlainTextResponse("OK"+n)


@router.get("/payments/robokassa/success")
@router.get("/payments/robokassa/fail")
async def back(request:Request):
    # The return URL is public and carries no proof of payment.
    return RedirectResponse("/api/account/#plan",303,headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer"})
