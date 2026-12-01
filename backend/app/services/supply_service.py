"""适种筛选与留用编排：植被恢复 ⇄ 种质保存 之间的协同业务。

业务链条：
1. 施工队按坡向、面积、作业期登记「适种筛选凭单」，凭单保存原始条件。
2. 施工队按凭单条件检索候补种质批次，翻页查看并标记自己不选的批次及原因。
   翻页、已看批次、实际选择的原始条件都会留痕，批次状态变化不会改写凭单条件。
3. 施工队对某个批次提交「留用申请」，种质库受理后按到达顺序排队。
4. 种质库签出时重新核验凭单条件与批次状态：同一批次只有一份，
   只有第一笔核验通过的申请能真正占用它，其余申请保留但需要补充或改选。
5. 植被恢复凭实际签出的批次办理「补种调整」，并能从凭单找回当时的原条件。
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from app.store import store

BATCH = "seed_batch"
VOUCHER = "seed_fit_voucher"
RESERVATION = "seed_reservation"

STATUS_AVAILABLE = "可用"
STATUS_RESERVED = "已预留"
STATUS_ISSUED = "已签出"
STATUS_FROZEN = "冻结"

RESERVATION_PENDING = "待受理"
RESERVATION_ACCEPTED = "已受理"
RESERVATION_ISSUED = "已签出"
RESERVATION_REPLACED = "已改选"
RESERVATION_WAITLIST = "候补"
RESERVATION_REJECTED = "已驳回"
RESERVATION_CLOSED = "已关闭"

VOUCHER_OPEN = "已受理"
VOUCHER_ISSUED = "已签出"

LEVEL_PRIMARY = "首选"
LEVEL_BACKUP = "备选"
LEVEL_CANDIDATE = "候补"

QUALIFIED = "符合"
UNQUALIFIED = "不适用"

ACTIVE_RESERVATIONS = {RESERVATION_PENDING, RESERVATION_ACCEPTED}

# 签出是“先核验后占用”，读改写必须串行，避免两笔申请同时通过核验。
_LOCK = threading.RLock()

# 坡向顺序：条件筛选后“首选”按这个顺序排，同坡向优先，其次全坡向。
SLOPE_RANK = {"陡坡": 0, "缓坡": 1, "缓坡/陡坡": 2, "全坡向": 2}


def _today() -> str:
    return date.today().isoformat()


def _rows(name: str) -> list[dict[str, Any]]:
    return store.aux_rows(name)


def _find(name: str, entry_id: int) -> dict[str, Any] | None:
    for row in _rows(name):
        if int(row.get("id", 0)) == entry_id:
            return row
    return None


def _next_id(name: str) -> int:
    return max((int(row.get("id", 0)) for row in _rows(name)), default=0) + 1


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _parse_area(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("亩", "")
    try:
        return float(text)
    except ValueError:
        return None


def _slope_matches(batch: dict[str, Any], slope: str) -> bool:
    suitable = str(batch.get("适生坡向") or "")
    if suitable in ("全坡向", "缓坡/陡坡", "不限"):
        return True
    return slope in [part.strip() for part in suitable.split("/") if part.strip()]


def _window_label(condition: dict[str, Any]) -> str:
    return f"{condition.get('作业期起') or '不限'}~{condition.get('作业期止') or '不限'}"


def _audit(voucher: dict[str, Any], action: str, note: str, when: str | None = None) -> None:
    voucher.setdefault("审计记录", []).append(
        {"时间": when or _today() + "T00:00:00", "动作": action, "说明": note}
    )


def _batch_by_id(batch_id: int) -> dict[str, Any] | None:
    return _find(BATCH, batch_id)


def _searchable_batches() -> list[dict[str, Any]]:
    """候选范围：已签出的批次不再参与检索，冻结批次仍列出但标为候补并说明原因。"""
    return [row for row in _rows(BATCH) if row.get("status") != STATUS_ISSUED]


def evaluate_batch(batch: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    """按凭单原始条件判断批次是否适种，并给出可读原因。"""
    reasons: list[str] = []
    slope = str(condition.get("坡向") or "")
    area = _parse_area(condition.get("面积"))
    start = _parse_date(condition.get("作业期起"))
    end = _parse_date(condition.get("作业期止"))
    batch_start = _parse_date(batch.get("作业期起"))
    batch_end = _parse_date(batch.get("作业期止"))

    if slope and not _slope_matches(batch, slope):
        reasons.append(f"适生坡向为{batch.get('适生坡向')}，不适用于{slope}地块")

    suitable_area = _parse_area(batch.get("适宜面积"))
    if area is not None and suitable_area is not None and suitable_area < area:
        reasons.append(f"适宜面积{suitable_area:g}亩小于地块{area:g}亩")

    # 批次作业期必须完全覆盖地块作业期：开工当天没有可用种质就不能算适种。
    if start and batch_start and batch_start > start:
        reasons.append(
            f"批次作业期自{batch.get('作业期起')}起，晚于地块开工日{start.isoformat()}"
            f"（地块作业期{_window_label(condition)}）"
        )
    if end and batch_end and batch_end < end:
        reasons.append(
            f"批次作业期止于{batch.get('作业期止')}，早于地块收工日{end.isoformat()}"
            f"（地块作业期{_window_label(condition)}）"
        )

    if batch.get("status") == STATUS_FROZEN:
        reasons.append("批次已冻结，活性复检完成前不能使用")

    return {
        "批次ID": batch.get("id"),
        "批次编号": batch.get("批次编号"),
        "适用": not reasons,
        "结论": QUALIFIED if not reasons else UNQUALIFIED,
        "原因": reasons,
    }


def _rank(entry: dict[str, Any], condition: dict[str, Any]) -> tuple[int, int, float, int]:
    """排序：适种优先，其次坡向贴合、面积刚好够、作业期越早越优先。"""
    qualified = 0 if evaluate_batch(entry, condition)["适用"] else 1
    slope_rank = SLOPE_RANK.get(str(entry.get("适生坡向") or ""), 3)
    if str(entry.get("适生坡向")) == str(condition.get("坡向")):
        slope_rank = 0
    slack = _parse_area(entry.get("适宜面积")) or 0.0
    start = _parse_date(entry.get("作业期起"))
    return (qualified, slope_rank, slack, start.toordinal() if start else 0)


def _levels(rows: list[dict[str, Any]], condition: dict[str, Any]) -> list[dict[str, Any]]:
    """搜索顺序：第一页第一条是首选；可用看得到但状态不合适的做备选；其余做候补。"""
    ordered = sorted(rows, key=lambda row: _rank(row, condition))
    qualified_ids = {
        int(row.get("id", 0)) for row in ordered if evaluate_batch(row, condition)["适用"]
    }
    first_qualified = next(
        (int(row.get("id", 0)) for row in ordered if int(row.get("id", 0)) in qualified_ids),
        None,
    )
    graded: list[dict[str, Any]] = []
    for index, entry in enumerate(ordered):
        verdict = evaluate_batch(entry, condition)
        batch_id = int(entry.get("id", 0))
        if batch_id not in qualified_ids:
            level = LEVEL_CANDIDATE
        elif batch_id == first_qualified:
            level = LEVEL_PRIMARY
        else:
            level = LEVEL_BACKUP
        graded.append({
            "批次ID": entry.get("id"),
            "批次编号": entry.get("批次编号"),
            "物种名称": entry.get("物种名称"),
            "适生坡向": entry.get("适生坡向"),
            "适宜面积": entry.get("适宜面积"),
            "作业期起": entry.get("作业期起"),
            "作业期止": entry.get("作业期止"),
            "批次状态": entry.get("status"),
            "等级": level,
            "适种结论": verdict["结论"],
            "不适原因": verdict["原因"],
            "排序序号": index + 1,
        })
    return graded


# ---------------------------------------------------------------- 凭单


def list_vouchers(
    *, 坡向: str | None = None, 施工队: str | None = None, 地块名称: str | None = None,
    page: int = 1, size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(_rows(VOUCHER))
    if 坡向:
        rows = [row for row in rows if 坡向 in str(row.get("坡向"))]
    if 施工队:
        rows = [row for row in rows if 施工队 in str(row.get("施工队"))]
    if 地块名称:
        rows = [row for row in rows if 地块名称 in str(row.get("地块名称"))]
    total = len(rows)
    start = (page - 1) * size
    return rows[start:start + size], total


def get_voucher(voucher_id: int) -> dict[str, Any] | None:
    return _find(VOUCHER, voucher_id)


def create_voucher(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    slope = str(values.get("坡向") or "").strip()
    area = _parse_area(values.get("面积"))
    start = _parse_date(values.get("作业期起"))
    end = _parse_date(values.get("作业期止"))
    team = str(values.get("施工队") or "").strip()
    plot = str(values.get("地块名称") or "").strip()
    if not slope or area is None or start is None or end is None or not team or not plot:
        return None, "登记适种筛选凭单需要施工队、地块名称、坡向、面积和作业期起止"
    if start > end:
        return None, "作业期起不能晚于作业期止"
    voucher_id = _next_id(VOUCHER)
    now = _today() + "T09:00:00"
    condition = {
        "施工队": team,
        "地块名称": plot,
        "坡向": slope,
        "面积": area,
        "作业期起": start.isoformat(),
        "作业期止": end.isoformat(),
    }
    voucher = {
        "id": voucher_id,
        "status": VOUCHER_OPEN,
        "pending": True,
        "abnormal": False,
        "凭单编号": f"SF-{date.today().year}-{voucher_id:03d}",
        **condition,
        "原始条件": dict(condition),
        "条件版本": 1,
        "创建时间": now,
        "实际选择批次ID": None,
        "实际选择批次编号": "",
        "实际选择等级": "",
        "实际选择时间": "",
        "选择状态": "未选择",
        "已看批次": [],
        "翻页记录": [],
        "不适用说明": [],
        "留用申请记录": [],
        "审计记录": [{"时间": now, "动作": "创建凭单", "说明": "登记地块筛选条件"}],
    }
    _rows(VOUCHER).append(voucher)
    return voucher, f"适种筛选凭单已登记：{voucher['凭单编号']}（{slope}，{area:g}亩）"


def search_batches(
    voucher_id: int,
    *,
    page: int = 1,
    size: int = 1,
    record: bool = True,
) -> tuple[dict[str, Any] | None, str]:
    """按凭单原始条件检索候补批次；每次都从原始条件出发，不受批次后续状态影响。

    同一条翻页记录只留一条，重复查看同一页会更新查看时间，不重复追加，
    这样“看了几页、每页看到哪些批次”始终可追查。
    """
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    condition = dict(voucher["原始条件"])
    graded = _levels(_searchable_batches(), condition)
    total = len(graded)
    start = (page - 1) * size
    page_rows = graded[start:start + size]
    if record:
        stamp = _today() + "T09:30:00"
        record_row = {
            "页码": page,
            "每页数量": size,
            "批次IDs": [row["批次ID"] for row in page_rows],
            "条件快照": dict(condition),
            "条件版本": voucher.get("条件版本", 1),
            "查看时间": stamp,
        }
        history = [
            item for item in voucher.setdefault("翻页记录", [])
            if not (item.get("页码") == page and item.get("每页数量") == size)
        ]
        history.append(record_row)
        voucher["翻页记录"] = sorted(history, key=lambda item: item["页码"])
        seen = {int(item["批次ID"]): item for item in voucher.setdefault("已看批次", [])}
        for row in page_rows:
            batch_id = int(row["批次ID"])
            if batch_id in seen:
                item = seen[batch_id]
                item["最近页码"] = page
                item["页码"] = sorted({*item.get("页码", []), page})
                item["等级"] = row["等级"]
                item["最近查看时间"] = stamp
            else:
                voucher["已看批次"].append({
                    "批次ID": batch_id,
                    "批次编号": row["批次编号"],
                    "首次页码": page,
                    "最近页码": page,
                    "页码": [page],
                    "等级": row["等级"],
                    "查看时间": stamp,
                    "最近查看时间": stamp,
                })
    return {
        "凭单ID": voucher_id,
        "凭单编号": voucher["凭单编号"],
        "条件版本": voucher.get("条件版本", 1),
        "原始条件": dict(voucher["原始条件"]),
        "items": page_rows,
        "total": total,
        "page": page,
        "size": size,
        "pages": max((total + size - 1) // size, 1),
        "已看批次": list(voucher["已看批次"]),
        "翻页记录": list(voucher["翻页记录"]),
    }, f"凭单「{voucher['凭单编号']}」按原条件检索到 {total} 个批次"


def _is_explained_unfit(voucher: dict[str, Any], batch_id: int) -> bool:
    return any(int(item.get("批次ID", 0)) == int(batch_id) for item in voucher.get("不适用说明", []))


def choose_batch(voucher_id: int, batch_id: int, level: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """记录实际选择；所选批次必须是这次筛选真正检索过且符合地块条件的。"""
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    batch = _batch_by_id(batch_id)
    if batch is None:
        return None, f"候补种质批次 {batch_id} 不存在"
    verdict = evaluate_batch(batch, voucher["原始条件"])
    if not verdict["适用"]:
        return None, "所选批次不适种，不能作为实际选择：" + "；".join(verdict["原因"])
    if _is_explained_unfit(voucher, batch_id):
        return None, f"批次{batch.get('批次编号')}已在凭单中说明为不适用，不能作为实际选择"
    if batch.get("status") == STATUS_FROZEN:
        return None, f"批次{batch.get('批次编号')}已冻结，不能作为实际选择"
    if batch.get("status") == STATUS_ISSUED:
        return None, f"批次{batch.get('批次编号')}已签出，不能作为实际选择"
    seen_ids = {int(item["批次ID"]) for item in voucher.get("已看批次", [])}
    if batch_id not in seen_ids:
        return None, "所选批次不在本次筛选已看批次中，请先检索并翻页确认"
    graded = next(
        (
            item for item in _levels(_searchable_batches(), voucher["原始条件"])
            if int(item["批次ID"]) == batch_id
        ),
        None,
    )
    if graded is None:
        return None, f"批次{batch.get('批次编号')}已签出或不在候选中，不能作为实际选择"
    voucher.update({
        "实际选择批次ID": batch_id,
        "实际选择批次编号": batch.get("批次编号"),
        "实际选择等级": level or graded["等级"],
        "实际选择时间": _today() + "T09:40:00",
        "选择状态": "有效",
    })
    _audit(voucher, "选择批次", f"选择{graded['等级']}批次 {batch.get('批次编号')}")
    return voucher, f"凭单「{voucher['凭单编号']}」已选择{batch.get('批次编号')}"


def mark_unfit(voucher_id: int, batch_id: int, reason: str) -> tuple[dict[str, Any] | None, str]:
    """给不适用批次登记原因；登记后该批次不会被当成正式补种来源。"""
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    batch = _batch_by_id(batch_id)
    if batch is None:
        return None, f"候补种质批次 {batch_id} 不存在"
    if not str(reason or "").strip():
        return None, "说明不适用原因不能为空"
    verdict = evaluate_batch(batch, voucher["原始条件"])
    record = {
        "批次ID": batch_id,
        "批次编号": batch.get("批次编号"),
        "原因": str(reason).strip(),
        "系统判定": verdict["原因"],
        "登记时间": _today() + "T09:35:00",
        "能否正式补种": False,
    }
    existing = [item for item in voucher["不适用说明"] if int(item["批次ID"]) == batch_id]
    if existing:
        voucher["不适用说明"] = [
            item for item in voucher["不适用说明"] if int(item["批次ID"]) != batch_id
        ]
    voucher["不适用说明"].append(record)
    _audit(voucher, "说明不适种", f"{batch.get('批次编号')}：{record['原因']}")
    return record, f"已记录批次{batch.get('批次编号')}的不适用原因"


# ---------------------------------------------------------------- 留用


def list_reservations(
    *,
    batch_id: int | None = None,
    voucher_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(_rows(RESERVATION))
    if batch_id is not None:
        rows = [row for row in rows if int(row.get("批次ID", 0)) == batch_id]
    if voucher_id is not None:
        rows = [row for row in rows if int(row.get("凭单ID", 0)) == voucher_id]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    total = len(rows)
    start = (page - 1) * size
    return rows[start:start + size], total


def get_reservation(reservation_id: int) -> dict[str, Any] | None:
    return _find(RESERVATION, reservation_id)


def request_reservation(
    voucher_id: int, batch_id: int, reason: str = ""
) -> tuple[dict[str, Any] | None, str]:
    """施工队向种质库办理留用：同一批次允许多笔申请排队，签出时再抢占用。"""
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    batch = _batch_by_id(batch_id)
    if batch is None:
        return None, f"候补种质批次 {batch_id} 不存在"
    verdict = evaluate_batch(batch, voucher["原始条件"])
    if not verdict["适用"]:
        return None, "所选批次不适种，不能用于正式补种：" + "；".join(verdict["原因"])
    if _is_explained_unfit(voucher, batch_id):
        return None, f"批次{batch.get('批次编号')}已在凭单中说明为不适用，不能用于正式补种"
    if int(voucher.get("实际选择批次ID") or 0) != batch_id:
        return None, "留用申请必须针对凭单实际选择的批次，请先按原条件选择该批次"
    if batch.get("status") == STATUS_ISSUED:
        return None, f"批次{batch.get('批次编号')}已签出，不能重复留用"
    existing = [
        row for row in _rows(RESERVATION)
        if int(row.get("凭单ID", 0)) == voucher_id
        and int(row.get("批次ID", 0)) == batch_id
        and row.get("status") in ACTIVE_RESERVATIONS
    ]
    if existing:
        return existing[0], f"该凭单对批次{batch.get('批次编号')}已有留用申请 {existing[0]['编号']}"
    reservation_id = _next_id(RESERVATION)
    reservation = {
        "id": reservation_id,
        "status": RESERVATION_PENDING,
        "pending": True,
        "abnormal": False,
        "编号": f"LY-{date.today().year}-{reservation_id:03d}",
        "凭单ID": voucher_id,
        "凭单编号": voucher.get("凭单编号"),
        "批次ID": batch_id,
        "批次编号": batch.get("批次编号"),
        "申请等级": voucher.get("实际选择等级") or LEVEL_PRIMARY,
        "申请原因": str(reason or "").strip() or "按适种筛选凭单办理留用",
        "申请时间": _today() + "T09:50:00",
        "受理时间": "",
        "受理序号": None,
        "申请时条件": dict(voucher["原始条件"]),
        "核验状态": None,
        "核验时间": "",
        "核验说明": "",
        "签出时间": "",
        "驳回原因": "",
    }
    _rows(RESERVATION).append(reservation)
    voucher.setdefault("留用申请记录", []).append(reservation_id)
    _audit(voucher, "提交留用", f"{reservation['编号']} 申请留用 {batch.get('批次编号')}")
    return reservation, f"留用申请 {reservation['编号']} 已提交，等待种质库受理"


def accept_reservation(reservation_id: int) -> tuple[dict[str, Any] | None, str]:
    """种质库受理：只登记排队顺序，不占用批次；两支施工队可以先后受理同一首选。"""
    with _LOCK:
        reservation = get_reservation(reservation_id)
        if reservation is None:
            return None, f"留用申请 {reservation_id} 不存在"
        if reservation.get("status") != RESERVATION_PENDING:
            return None, f"留用申请 {reservation['编号']} 当前为{reservation.get('status')}，不能重复受理"
        batch = _batch_by_id(int(reservation["批次ID"]))
        if batch is None:
            return None, "留用申请关联的批次已不存在"
        if batch.get("status") == STATUS_ISSUED:
            return None, f"批次{batch.get('批次编号')}已签出，无法受理"
        accepted = [
            row for row in _rows(RESERVATION)
            if int(row.get("批次ID", 0)) == int(reservation["批次ID"])
            and row.get("status") in (RESERVATION_ACCEPTED, RESERVATION_ISSUED)
        ]
        reservation.update({
            "status": RESERVATION_ACCEPTED,
            "pending": True,
            "受理时间": _today() + "T10:00:00",
            "受理序号": len(accepted) + 1,
        })
        voucher = get_voucher(int(reservation["凭单ID"]))
        if voucher is not None:
            _audit(voucher, "留用受理", f"{reservation['编号']} 排队序号 {reservation['受理序号']}")
        return reservation, (
            f"留用申请 {reservation['编号']} 已受理，排队序号 {reservation['受理序号']}；"
            f"批次{batch.get('批次编号')}仅一份，签出时按受理顺序核验"
        )


def _queue_for_batch(batch_id: int) -> list[dict[str, Any]]:
    """同一批次的签出顺序：只看已受理的申请，按受理序号先后。"""
    rows = [
        row for row in _rows(RESERVATION)
        if int(row.get("批次ID", 0)) == batch_id
        and row.get("status") in (RESERVATION_ACCEPTED, RESERVATION_ISSUED)
    ]
    return sorted(
        rows, key=lambda row: (int(row.get("受理序号") or 10**6), int(row.get("id", 0)))
    )


def issue_reservation(reservation_id: int) -> tuple[dict[str, Any] | None, str]:
    """种质库签出：核验凭单原始条件与批次状态，同一批次只有第一笔能实际占用。

    返回 None 表示“这笔申请不能签出”，调用方应保持原状态不变；
    返回申请对象但状态为「候补」表示核验没抢到唯一批次，需要改选或等补货。
    """
    with _LOCK:
        reservation = get_reservation(reservation_id)
        if reservation is None:
            return None, f"留用申请 {reservation_id} 不存在"
        if reservation.get("status") != RESERVATION_ACCEPTED:
            return None, f"留用申请 {reservation['编号']} 当前为{reservation.get('status')}，不能签出"
        voucher = get_voucher(int(reservation["凭单ID"]))
        if voucher is None:
            return None, "留用申请关联的适种筛选凭单已不存在"
        batch = _batch_by_id(int(reservation["批次ID"]))
        if batch is None:
            return None, "留用申请关联的批次已不存在"

        now = _today() + "T10:10:00"
        queue = _queue_for_batch(int(reservation["批次ID"]))
        holder_id = batch.get("实际占用申请ID")

        if batch.get("status") == STATUS_ISSUED or holder_id:
            holder = get_reservation(int(holder_id)) if holder_id else None
            holder_no = holder["编号"] if holder else "其他申请"
            reservation.update({
                "status": RESERVATION_WAITLIST,
                "pending": True,
                "核验状态": "批次已被占用",
                "核验时间": now,
                "核验说明": f"批次{batch.get('批次编号')}已由 {holder_no} 实际占用",
                "驳回原因": "同一批次只有一份，本次未实际占用，需改选备选批次或等补货",
            })
            _audit(voucher, "签出未占用", f"{reservation['编号']} 候选后置，批次已被占用")
            return reservation, (
                f"批次{batch.get('批次编号')}已签出给 {holder_no}；"
                f"{reservation['编号']} 转为候补，需改选备选批次或等补货"
            )

        verdict = evaluate_batch(batch, voucher["原始条件"])
        if _is_explained_unfit(voucher, int(batch.get("id", 0))):
            verdict = {
                **verdict,
                "适用": False,
                "原因": [*verdict["原因"], "凭单已登记该批次不适用说明"],
            }
        if not verdict["适用"]:
            reservation.update({
                "status": RESERVATION_REJECTED,
                "pending": False,
                "abnormal": True,
                "核验状态": "不适种",
                "核验时间": now,
                "核验说明": "；".join(verdict["原因"]),
                "驳回原因": "批次不符合凭单原始条件，不能用于正式补种",
            })
            _audit(voucher, "签出驳回", f"{reservation['编号']} 批次不适种")
            return reservation, f"批次{batch.get('批次编号')}不符合地块适种条件，留用申请已驳回"

        if queue and int(queue[0].get("id", 0)) != int(reservation["id"]):
            first = queue[0]
            return None, (
                f"同批次存在更早受理的申请 {first['编号']}（受理序号 {first.get('受理序号')}），"
                "需先处理该申请，本申请保持已受理"
            )

        reservation.update({
            "status": RESERVATION_ISSUED,
            "pending": False,
            "核验状态": "核验通过",
            "核验时间": now,
            "核验说明": f"凭单「{voucher['凭单编号']}」原始条件核验通过，批次唯一占用",
            "签出时间": now,
        })
        batch.update({
            "status": STATUS_ISSUED,
            "pending": False,
            "实际占用申请ID": int(reservation["id"]),
            "签出时间": now,
        })
        voucher.update({
            "status": VOUCHER_ISSUED,
            "pending": False,
            "选择状态": "已签出",
        })
        _audit(voucher, "签出", f"{reservation['编号']} 实际占用批次 {batch.get('批次编号')}")

        affected: list[dict[str, Any]] = []
        for other in queue[1:]:
            other.update({
                "status": RESERVATION_WAITLIST,
                "pending": True,
                "核验状态": "批次已被占用",
                "核验时间": now,
                "核验说明": f"批次{batch.get('批次编号')}已由 {reservation['编号']} 实际占用",
                "驳回原因": "同一批次只有一份，需改选备选批次或等补货",
            })
            other_voucher = get_voucher(int(other["凭单ID"]))
            if other_voucher is not None:
                _audit(other_voucher, "签出未占用", f"{other['编号']} 候选后置，批次已被占用")
            affected.append(other)
        return reservation, (
            f"{reservation['编号']} 已签出，批次{batch.get('批次编号')}由本申请实际占用"
            + (f"；同批次 {len(affected)} 笔申请转为候补" if affected else "")
        )


def verify_reservation(reservation_id: int) -> tuple[dict[str, Any] | None, str]:
    """种质保存按凭单核验一次留用：列出凭单原条件、批次结论与可签出性，不改状态。"""
    reservation = get_reservation(reservation_id)
    if reservation is None:
        return None, f"留用申请 {reservation_id} 不存在"
    voucher = get_voucher(int(reservation["凭单ID"]))
    if voucher is None:
        return None, "留用申请关联的适种筛选凭单已不存在"
    batch = _batch_by_id(int(reservation["批次ID"]))
    if batch is None:
        return None, "留用申请关联的批次已不存在"
    verdict = evaluate_batch(batch, voucher["原始条件"])
    explained = _is_explained_unfit(voucher, int(batch.get("id", 0)))
    queue = _queue_for_batch(int(reservation["批次ID"]))
    first = queue[0] if queue else None
    checks = [
        {"检查项": "凭单原始条件", "结论": "一致", "说明": (
            f"{voucher['原始条件'].get('坡向')} / {voucher['原始条件'].get('面积')}亩 / "
            f"{_window_label(voucher['原始条件'])}"
        )},
        {"检查项": "批次适种判定", "结论": verdict["结论"], "说明": "；".join(verdict["原因"]) or "符合"},
        {"检查项": "不适用说明", "结论": "已登记不适用" if explained else "无", "说明": (
            "凭单已说明该批次不能正式补种" if explained else ""
        )},
        {"检查项": "批次占用", "结论": str(batch.get("status")), "说明": (
            f"当前占用申请 {batch.get('实际占用申请ID')}" if batch.get("实际占用申请ID") else "尚未被占用"
        )},
        {"检查项": "受理顺序", "结论": (
            "轮到本申请" if first and int(first.get("id", 0)) == int(reservation["id"])
            else f"需先处理 {first['编号']}" if first else "无排队"
        ), "说明": f"本申请受理序号 {reservation.get('受理序号')}"},
    ]
    can_issue = (
        reservation.get("status") == RESERVATION_ACCEPTED
        and verdict["适用"]
        and not explained
        and batch.get("status") != STATUS_ISSUED
        and bool(first) and int(first.get("id", 0)) == int(reservation["id"])
    )
    return {
        "留用申请": reservation,
        "凭单": voucher,
        "原条件": dict(voucher["原始条件"]),
        "批次": batch,
        "检查项": checks,
        "可以签出": can_issue,
    }, (
        f"留用申请 {reservation['编号']} 核验完成："
        + ("可以签出" if can_issue else "暂不能签出")
    )


def replace_reservation(
    reservation_id: int, batch_id: int
) -> tuple[dict[str, Any] | None, str]:
    """签出未占用后改选备选：新申请继承凭单原条件，不受批次状态变化影响。"""
    original = get_reservation(reservation_id)
    if original is None:
        return None, f"留用申请 {reservation_id} 不存在"
    if original.get("status") not in (RESERVATION_WAITLIST, RESERVATION_REJECTED, RESERVATION_REPLACED):
        return None, "只有候补或已驳回的申请才能改选批次"
    voucher = get_voucher(int(original["凭单ID"]))
    if voucher is None:
        return None, "留用申请关联的凭单已不存在"
    target = _batch_by_id(batch_id)
    if target is None:
        return None, f"候补种质批次 {batch_id} 不存在"
    if target.get("status") == STATUS_ISSUED:
        return None, f"批次{target.get('批次编号')}已签出，不能改选"
    verdict = evaluate_batch(target, voucher["原始条件"])
    if not verdict["适用"]:
        return None, "改选批次不符合原条件：" + "；".join(verdict["原因"])
    if _is_explained_unfit(voucher, batch_id):
        return None, f"批次{target.get('批次编号')}已在凭单中说明为不适用，不能改选"
    seen_ids = {int(item["批次ID"]) for item in voucher.get("已看批次", [])}
    if batch_id not in seen_ids:
        return None, "改选批次不在凭单已看批次中，请按原条件重新检索后再选"
    graded = next(
        (
            item for item in _levels(_searchable_batches(), voucher["原始条件"])
            if int(item["批次ID"]) == batch_id
        ),
        None,
    )
    if graded is None:
        return None, f"批次{target.get('批次编号')}已签出或不在候选中，不能改选"
    # 改选先落到凭单的实际选择上，再由留用申请继承这条选择。
    voucher.update({
        "实际选择批次ID": batch_id,
        "实际选择批次编号": target.get("批次编号"),
        "实际选择等级": graded["等级"],
        "实际选择时间": _today() + "T10:20:00",
        "选择状态": "已改选",
    })
    new, message = request_reservation(
        int(original["凭单ID"]), batch_id, f"由 {original['编号']} 改选"
    )
    if new is None:
        return None, message
    original.update({"status": RESERVATION_REPLACED, "pending": False})
    new["来自申请"] = int(original["id"])
    _audit(voucher, "改选批次", f"{original['编号']} 已留痕改选为 {new['编号']}")
    _audit(voucher, "改选批次", f"{original['编号']} 改选为 {new['编号']}")
    return new, f"{original['编号']} 已改选批次{target.get('批次编号')}，新申请 {new['编号']} 待受理"


# ---------------------------------------------------------------- 协同视图


def batch_availability(batch_id: int) -> tuple[dict[str, Any] | None, str]:
    """核对某批次当前实际被哪笔申请占用、还有哪些申请在排队。"""
    batch = _batch_by_id(batch_id)
    if batch is None:
        return None, f"候补种质批次 {batch_id} 不存在"
    queue = _queue_for_batch(batch_id)
    holder_id = batch.get("实际占用申请ID")
    holder = get_reservation(int(holder_id)) if holder_id else None
    alternatives = []
    if batch.get("status") == STATUS_ISSUED:
        for reservation in _rows(RESERVATION):
            if reservation.get("status") in (RESERVATION_WAITLIST, RESERVATION_REJECTED):
                voucher = get_voucher(int(reservation["凭单ID"]))
                if voucher is None:
                    continue
                alternatives.append({
                    "申请编号": reservation["编号"],
                    "凭单编号": voucher.get("凭单编号"),
                    "候选批次": _alternatives_for(voucher, batch_id),
                })
    return {
        "批次": batch,
        "实际占用申请": holder,
        "排队": [
            {
                "申请编号": row["编号"],
                "凭单编号": row.get("凭单编号"),
                "状态": row.get("status"),
                "受理序号": row.get("受理序号"),
            }
            for row in queue
        ],
        "候补与备选建议": alternatives,
        "说明": (
            f"批次{batch.get('批次编号')}已被 {holder['编号']} 实际占用" if holder
            else f"批次{batch.get('批次编号')}尚未被占用，可签出"
        ),
    }, "候选批次核对完成"


def _alternatives_for(voucher: dict[str, Any], exclude_id: int) -> list[dict[str, Any]]:
    condition = dict(voucher.get("原始条件") or {})
    rows = [row for row in _rows(BATCH) if row.get("status") in (STATUS_AVAILABLE, STATUS_RESERVED)]
    rows = [row for row in rows if int(row.get("id", 0)) != exclude_id]
    graded = _levels(rows, condition)
    return graded[:3]


def voucher_trace(voucher_id: int) -> tuple[dict[str, Any] | None, str]:
    """凭单全程留痕：原条件、翻页、已看批次、实际选择、留用进展。"""
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    reservations = []
    for reservation_id in voucher.get("留用申请记录", []):
        reservation = get_reservation(int(reservation_id))
        if reservation is not None:
            reservations.append(reservation)
    return {
        "凭单": voucher,
        "原始条件": dict(voucher.get("原始条件") or {}),
        "条件版本": voucher.get("条件版本", 1),
        "翻页记录": list(voucher.get("翻页记录", [])),
        "已看批次": list(voucher.get("已看批次", [])),
        "实际选择": {
            "批次ID": voucher.get("实际选择批次ID"),
            "批次编号": voucher.get("实际选择批次编号"),
            "等级": voucher.get("实际选择等级"),
            "选择状态": voucher.get("选择状态"),
            "选择时间": voucher.get("实际选择时间"),
        },
        "不适用说明": list(voucher.get("不适用说明", [])),
        "留用申请": reservations,
        "审计记录": list(voucher.get("审计记录", [])),
    }, f"凭单「{voucher.get('凭单编号')}」可以按原条件追溯"


def reservation_options(voucher_id: int, exclude_batch_id: int | None = None) -> tuple[dict[str, Any] | None, str]:
    """找替代批次：始终用凭单原始条件重新检索，目标批次是否已签出不改变条件。"""
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    condition = dict(voucher["原始条件"])
    rows = [
        row for row in _rows(BATCH)
        if row.get("status") in (STATUS_AVAILABLE, STATUS_RESERVED)
        and int(row.get("id", 0)) != int(exclude_batch_id or 0)
    ]
    graded = _levels(rows, condition)
    usable = [item for item in graded if item["适种结论"] == QUALIFIED]
    return {
        "凭单ID": voucher_id,
        "凭单编号": voucher.get("凭单编号"),
        "原条件": condition,
        "条件版本": voucher.get("条件版本", 1),
        "首选": usable[0] if usable else None,
        "备选": usable[1:],
        "候补": [item for item in graded if item["适种结论"] != QUALIFIED],
    }, (
        f"按原条件为凭单「{voucher.get('凭单编号')}」找到 {len(usable)} 个可用替代批次"
    )


def restoration_plan(voucher_id: int) -> tuple[dict[str, Any] | None, str]:
    """植被恢复办理补种调整：只认实际签出的批次，同时带回原筛选条件。"""
    voucher = get_voucher(voucher_id)
    if voucher is None:
        return None, f"适种筛选凭单 {voucher_id} 不存在"
    issued = [
        reservation for reservation in _rows(RESERVATION)
        if int(reservation.get("凭单ID", 0)) == voucher_id
        and reservation.get("status") == RESERVATION_ISSUED
    ]
    if not issued:
        return None, "凭单还没有实际签出的批次，不能办理正式补种调整"
    approved = issued[0]
    batch = _batch_by_id(int(approved["批次ID"]))
    restrictions = list(voucher.get("不适用说明", []))
    return {
        "凭单": voucher,
        "原条件": dict(voucher.get("原始条件") or {}),
        "实际获准批次": batch,
        "获准申请": approved,
        "不能用于正式补种": restrictions,
        "说明": (
            f"凭单「{voucher.get('凭单编号')}」按原条件为"
            f"{voucher.get('坡向')}地块补种，实际获准批次 {batch.get('批次编号') if batch else ''}"
        ),
    }, "可以按实际获准批次办理补种调整"


def supply_dashboard() -> dict[str, Any]:
    """协同看板：把批次、凭单和留用申请的当前状态汇总出来。"""
    batches = _rows(BATCH)
    vouchers = _rows(VOUCHER)
    reservations = _rows(RESERVATION)
    return {
        "batch_by_status": {
            status: sum(1 for row in batches if row.get("status") == status)
            for status in (STATUS_AVAILABLE, STATUS_RESERVED, STATUS_ISSUED, STATUS_FROZEN)
        },
        "reservation_by_status": {
            status: sum(1 for row in reservations if row.get("status") == status)
            for status in (
                RESERVATION_PENDING, RESERVATION_ACCEPTED, RESERVATION_ISSUED,
                RESERVATION_WAITLIST, RESERVATION_REPLACED, RESERVATION_REJECTED,
                RESERVATION_CLOSED,
            )
        },
        "vouchers": [
            {
                "凭单ID": row["id"],
                "凭单编号": row.get("凭单编号"),
                "施工队": row.get("施工队"),
                "地块名称": row.get("地块名称"),
                "坡向": row.get("坡向"),
                "面积": row.get("面积"),
                "作业期起": row.get("作业期起"),
                "作业期止": row.get("作业期止"),
                "实际选择批次ID": row.get("实际选择批次ID"),
                "实际选择批次编号": row.get("实际选择批次编号"),
                "选择状态": row.get("选择状态"),
                "状态": row.get("status"),
            }
            for row in vouchers
        ],
        "reservations": [
            {
                "申请ID": row["id"],
                "编号": row.get("编号"),
                "凭单编号": row.get("凭单编号"),
                "批次编号": row.get("批次编号"),
                "状态": row.get("status"),
                "核验状态": row.get("核验状态"),
                "受理序号": row.get("受理序号"),
            }
            for row in reservations
        ],
    }


def apply_restoration_adjustment(
    voucher_id: int, restoration_id: int
) -> tuple[dict[str, Any] | None, str]:
    """植被恢复办理补种调整：只允许使用凭单实际签出的批次。

    调整时把实际获准批次写回恢复记录，并保留凭单原始条件，
    后续复查可以直接从恢复记录找回当初为什么选这一批。
    """
    plan, message = restoration_plan(voucher_id)
    if plan is None:
        return None, message
    restoration = store.find("restoration", restoration_id)
    if restoration is None:
        return None, f"恢复记录 {restoration_id} 不存在或已归档"
    batch = plan["实际获准批次"]
    approved = plan["获准申请"]
    if batch is None:
        return None, "实际获准批次已失效，不能办理补种调整"
    condition = plan["原条件"]
    species = str(restoration.get("种植物种") or "").strip()
    batch_species = str(batch.get("物种名称") or "").strip()
    if batch_species and batch_species not in species:
        species = f"{species}、{batch_species}（补种）" if species else batch_species
    restoration.update({
        "种植物种": species,
        "status": "实施中",
        "pending": True,
        "补种批次ID": int(batch.get("id", 0)),
        "补种批次编号": batch.get("批次编号"),
        "补种凭单ID": voucher_id,
        "补种凭单编号": plan["凭单"].get("凭单编号"),
        "补种原条件": dict(condition),
        "补种数量": f"{condition.get('面积')}亩",
        "补种申请编号": approved.get("编号"),
        "备注说明": (
            f"按适种筛选凭单{plan['凭单'].get('凭单编号')}办理补种，"
            f"实际获准批次{batch.get('批次编号')}；原条件："
            f"{condition.get('坡向')}、{condition.get('面积')}亩、"
            f"{_window_label(condition)}"
        ),
    })
    return {
        "恢复记录": restoration,
        "实际获准批次": batch,
        "原条件": dict(condition),
        "凭单编号": plan["凭单"].get("凭单编号"),
        "不能用于正式补种": plan["不能用于正式补种"],
    }, (
        f"恢复记录「{restoration.get('恢复区域')}」已按批次{batch.get('批次编号')}办理补种调整，"
        f"原筛选条件已随记录保存"
    )
