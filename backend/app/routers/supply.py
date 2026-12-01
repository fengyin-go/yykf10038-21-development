"""适种筛选与留用协同 API：植被恢复施工队 ⇄ 种质库。

前缀：/api/supply
固定路径必须在 resource 路由的 /api/{module} 之前注册，见 app/routers/__init__.py。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import supply_service as supply

router = APIRouter(prefix="/api/supply", tags=["适种筛选与留用"])


class VoucherPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class ChoicePayload(BaseModel):
    batch_id: int
    level: str | None = None


class UnfitPayload(BaseModel):
    batch_id: int
    reason: str


class ReservationPayload(BaseModel):
    voucher_id: int
    batch_id: int
    reason: str = ""


class ReplacePayload(BaseModel):
    batch_id: int


class AdjustmentPayload(BaseModel):
    voucher_id: int
    restoration_id: int


def _found(result: dict[str, Any] | None, message: str) -> dict[str, Any]:
    if result is None:
        raise HTTPException(status_code=400, detail=message)
    return result


# ---------------------------------------------------------------- 批次


@router.get("/batches")
def list_batches(
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> dict[str, Any]:
    """候补种质批次清单：每一批只有一份，签出后不可再次占用。"""
    rows = [dict(row) for row in supply._rows(supply.BATCH)]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    total = len(rows)
    start = (page - 1) * size
    return {"ok": True, "items": rows[start:start + size], "total": total, "page": page, "size": size}


@router.get("/batches/{batch_id}")
def get_batch(batch_id: int) -> dict[str, Any]:
    row = supply._batch_by_id(batch_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"候补种质批次 {batch_id} 不存在")
    return {"ok": True, "batch": row}


@router.get("/batches/{batch_id}/availability")
def get_batch_availability(batch_id: int) -> dict[str, Any]:
    """核对批次实际被哪笔申请占用、还有哪些申请在排队、候补批次去哪找。"""
    data, message = supply.batch_availability(batch_id)
    if data is None:
        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, **data}


# ---------------------------------------------------------------- 凭单


@router.get("/vouchers")
def list_vouchers(
    坡向: str | None = Query(default=None),
    施工队: str | None = Query(default=None),
    地块名称: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> dict[str, Any]:
    items, total = supply.list_vouchers(
        坡向=坡向, 施工队=施工队, 地块名称=地块名称, page=page, size=size
    )
    return {"ok": True, "items": items, "total": total, "page": page, "size": size}


@router.post("/vouchers")
def create_voucher(payload: VoucherPayload) -> dict[str, Any]:
    voucher, message = supply.create_voucher(payload.values)
    if voucher is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "voucher": voucher}


@router.get("/vouchers/{voucher_id}")
def get_voucher(voucher_id: int) -> dict[str, Any]:
    voucher = supply.get_voucher(voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"适种筛选凭单 {voucher_id} 不存在")
    return {"ok": True, "voucher": voucher}


@router.get("/vouchers/{voucher_id}/search")
def search_batches(
    voucher_id: int,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=1, ge=1, le=200),
    record: bool = Query(default=True),
) -> dict[str, Any]:
    """按凭单原始条件检索；翻页会把地块条件、页码、已看批次一起留痕。"""
    result, message = supply.search_batches(voucher_id, page=page, size=size, record=record)
    if result is None:
        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, **result}


@router.post("/vouchers/{voucher_id}/choice")
def choose_batch(voucher_id: int, payload: ChoicePayload) -> dict[str, Any]:
    voucher, message = supply.choose_batch(voucher_id, payload.batch_id, payload.level)
    if voucher is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "voucher": voucher}


@router.post("/vouchers/{voucher_id}/unfit")
def mark_unfit(voucher_id: int, payload: UnfitPayload) -> dict[str, Any]:
    """不符合地块适种条件的批次可以说明原因，但不能进入正式补种。"""
    record, message = supply.mark_unfit(voucher_id, payload.batch_id, payload.reason)
    if record is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "record": record}


@router.get("/vouchers/{voucher_id}/trace")
def trace_voucher(voucher_id: int) -> dict[str, Any]:
    """凭单全程留痕：原条件、翻页、已看批次、实际选择、留用进展。"""
    data, message = supply.voucher_trace(voucher_id)
    if data is None:
        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, **data}


@router.get("/vouchers/{voucher_id}/options")
def voucher_options(
    voucher_id: int,
    exclude_batch_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """找替代批次：用原条件重新检索，批次状态变化不会丢掉原条件。"""
    data, message = supply.reservation_options(voucher_id, exclude_batch_id)
    if data is None:
        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, **data}


# ---------------------------------------------------------------- 留用


@router.get("/reservations")
def list_reservations(
    batch_id: int | None = Query(default=None),
    voucher_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> dict[str, Any]:
    items, total = supply.list_reservations(
        batch_id=batch_id, voucher_id=voucher_id, status=status, page=page, size=size
    )
    return {"ok": True, "items": items, "total": total, "page": page, "size": size}


@router.get("/reservations/{reservation_id}")
def get_reservation(reservation_id: int) -> dict[str, Any]:
    reservation = supply.get_reservation(reservation_id)
    if reservation is None:
        raise HTTPException(status_code=404, detail=f"留用申请 {reservation_id} 不存在")
    return {"ok": True, "reservation": reservation}


@router.post("/reservations")
def request_reservation(payload: ReservationPayload) -> dict[str, Any]:
    reservation, message = supply.request_reservation(
        payload.voucher_id, payload.batch_id, payload.reason
    )
    if reservation is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "reservation": reservation}


@router.post("/reservations/{reservation_id}/accept")
def accept_reservation(reservation_id: int) -> dict[str, Any]:
    """种质库受理：登记排队顺序，不占用批次。"""
    reservation, message = supply.accept_reservation(reservation_id)
    if reservation is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "reservation": reservation}


@router.get("/reservations/{reservation_id}/verify")
def verify_reservation(reservation_id: int) -> dict[str, Any]:
    """种质保存按适种筛选凭单核验本次留用，不改状态。"""
    data, message = supply.verify_reservation(reservation_id)
    if data is None:
        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, **data}


@router.post("/reservations/{reservation_id}/issue")
def issue_reservation(reservation_id: int) -> dict[str, Any]:
    """种质库签出：核验凭单原始条件，同一批次只有第一笔能实际占用。"""
    reservation, message = supply.issue_reservation(reservation_id)
    if reservation is None:
        raise HTTPException(status_code=409, detail=message)
    return {"ok": True, "message": message, "reservation": reservation}


@router.post("/reservations/{reservation_id}/replace")
def replace_reservation(reservation_id: int, payload: ReplacePayload) -> dict[str, Any]:
    """签出未占用后改选备选批次，新申请继承凭单原条件。"""
    reservation, message = supply.replace_reservation(reservation_id, payload.batch_id)
    if reservation is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "reservation": reservation}


# ---------------------------------------------------------------- 植被恢复 / 种质保存


@router.get("/vouchers/{voucher_id}/restoration-plan")
def get_restoration_plan(voucher_id: int) -> dict[str, Any]:
    """植被恢复按实际获准批次办理补种调整，并能找回原筛选条件。"""
    plan, message = supply.restoration_plan(voucher_id)
    if plan is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "plan": plan}


@router.post("/restoration-adjustments")
def create_restoration_adjustment(payload: AdjustmentPayload) -> dict[str, Any]:
    result, message = supply.apply_restoration_adjustment(
        payload.voucher_id, payload.restoration_id
    )
    if result is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, **result}


@router.get("/dashboard")
def get_supply_dashboard() -> dict[str, Any]:
    """适种筛选与留用协同看板。"""
    return {"ok": True, "dashboard": supply.supply_dashboard()}
