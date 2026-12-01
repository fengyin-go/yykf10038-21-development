"""适种筛选与留用协同的集成测试：坡向/面积/作业期筛选、翻页留痕、
同一批次唯一占用、改选与追溯、植被恢复补种调整。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient



@pytest.fixture
def client() -> TestClient:
    from app.main import app

    return TestClient(app)


def _search(client: TestClient, voucher_id: int, page: int, size: int = 1) -> dict:
    resp = client.get(f"/api/supply/vouchers/{voucher_id}/search?page={page}&size={size}")
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestVoucherCondition:
    def test_create_voucher_keeps_original_condition(self, client: TestClient):
        resp = client.post("/api/supply/vouchers", json={"values": {
            "施工队": "缓坡补植三队",
            "地块名称": "西坡C缓坡补植地块",
            "坡向": "缓坡",
            "面积": 4,
            "作业期起": "2026-12-10",
            "作业期止": "2026-12-18",
        }})
        assert resp.status_code == 200, resp.text
        voucher = resp.json()["voucher"]
        assert voucher["原始条件"]["坡向"] == "缓坡"
        assert voucher["原始条件"]["面积"] == 4.0
        assert voucher["条件版本"] == 1

    def test_create_voucher_requires_work_window(self, client: TestClient):
        resp = client.post("/api/supply/vouchers", json={"values": {
            "施工队": "缓坡补植三队",
            "地块名称": "西坡C缓坡补植地块",
            "坡向": "缓坡",
            "面积": 4,
        }})
        assert resp.status_code == 400
        assert "作业期" in resp.json()["detail"]


class TestSearchAndPaging:
    def test_paging_keeps_condition_and_records_trace(self, client: TestClient):
        first = _search(client, 1, 1)
        assert first["原始条件"]["坡向"] == "缓坡"
        assert first["原始条件"]["面积"] == 6.0
        assert first["page"] == 1
        first_ids = [item["批次编号"] for item in first["items"]]
        assert first_ids

        second = _search(client, 1, 2)
        assert second["原始条件"] == first["原始条件"]
        assert second["条件版本"] == 1
        assert [item["批次编号"] for item in second["items"]] != first_ids

        trace = client.get("/api/supply/vouchers/1/trace").json()
        assert [record["页码"] for record in trace["翻页记录"]] == [1, 2]
        seen = {item["批次编号"]: item for item in trace["已看批次"]}
        assert first_ids[0] in seen
        assert seen[first_ids[0]]["首次页码"] == 1
        assert trace["实际选择"]["批次编号"] == "ZY-2026-001"

    def test_condition_survives_batch_state_change(self, client: TestClient):
        before = _search(client, 1, 1)
        client.post("/api/supply/reservations/1/accept")
        client.post("/api/supply/reservations/1/issue")
        client.post("/api/supply/reservations/2/accept")
        client.post("/api/supply/reservations/2/issue")
        after = _search(client, 1, 1)
        assert after["原始条件"] == before["原始条件"]
        trace = client.get("/api/supply/vouchers/1/trace").json()
        assert trace["原始条件"]["坡向"] == "缓坡"
        assert trace["条件版本"] == 1

    def test_short_work_window_explains_unqualified_batches(self, client: TestClient):
        steep = _search(client, 2, 1)
        item = steep["items"][0]
        assert item["等级"] in ("首选", "候补")
        # 陡坡地块本周刚开工：作业期从 11-30 开始，只覆盖 12 月中旬起的批次只能做候补。
        flat = _search(client, 1, 2)
        assert flat["items"][0]["适种结论"] == "符合"
        assert flat["items"][0]["等级"] == "备选"


class TestUnfitExplanation:
    def test_unfit_batch_needs_reason_and_cannot_be_used(self, client: TestClient):
        resp = client.post("/api/supply/vouchers/1/unfit", json={
            "batch_id": 3, "reason": "云南松只适生陡坡，缓坡地块不能使用",
        })
        assert resp.status_code == 200, resp.text
        assert resp.json()["record"]["能否正式补种"] is False

        resp = client.post("/api/supply/vouchers/1/choice", json={"batch_id": 3})
        assert resp.status_code == 400
        assert "不适用" in resp.json()["detail"]

        resp = client.post("/api/supply/reservations", json={
            "voucher_id": 1, "batch_id": 3, "reason": "尝试使用不适用批次",
        })
        assert resp.status_code == 400
        assert "不适种" in resp.json()["detail"]

    def test_unfit_reason_must_not_be_empty(self, client: TestClient):
        resp = client.post("/api/supply/vouchers/1/unfit", json={"batch_id": 3, "reason": " "})
        assert resp.status_code == 400
        assert "原因" in resp.json()["detail"]


class TestUniqueOccupancy:
    def test_two_teams_apply_same_primary_and_only_one_occupies(self, client: TestClient):
        # 缓坡队与陡坡队已提交同一首选 ZY-2026-001，两笔都还在等确认。
        reservations = client.get("/api/supply/reservations?batch_id=1").json()["items"]
        assert {row["编号"] for row in reservations} == {"LY-2026-001", "LY-2026-002"}
        assert all(row["status"] == "待受理" for row in reservations)

        # 种质库先后受理：受理只排队，不占用批次。
        assert client.post("/api/supply/reservations/1/accept").status_code == 200
        assert client.post("/api/supply/reservations/2/accept").status_code == 200
        assert client.get("/api/supply/batches/1").json()["batch"]["status"] == "待签出"
        reservations = client.get("/api/supply/reservations?batch_id=1").json()["items"]
        assert {row["编号"]: row["受理序号"] for row in reservations} == {
            "LY-2026-001": 1, "LY-2026-002": 2,
        }

        # 陡坡队先办预留，但同批次缓坡队的申请受理更早。
        resp = client.post("/api/supply/reservations/2/issue")
        assert resp.status_code == 409
        assert "LY-2026-001" in resp.json()["detail"]
        still = client.get("/api/supply/reservations/2").json()["reservation"]
        assert still["status"] == "已受理"

        # 缓坡队已受理的申请先签出，陡坡队去补货。
        resp = client.post("/api/supply/reservations/1/issue")
        assert resp.status_code == 200, resp.text
        batch = client.get("/api/supply/batches/1").json()["batch"]
        assert batch["status"] == "已签出"
        assert batch["实际占用申请ID"] == 1

        slack = client.get("/api/supply/reservations/2").json()["reservation"]
        assert slack["status"] == "候补"
        assert "ZY-2026-001" in slack["核验说明"]

        # 再签一次不会重复占用：批次只被占用一次。
        resp = client.post("/api/supply/reservations/2/issue")
        assert resp.status_code == 409
        availability = client.get("/api/supply/batches/1/availability").json()
        assert availability["实际占用申请"]["编号"] == "LY-2026-001"
        assert sum(1 for row in availability["排队"] if row["状态"] == "已签出") == 1

    def test_waitlisted_team_can_switch_to_backup_from_original_condition(self, client: TestClient):
        client.post("/api/supply/reservations/1/accept")
        client.post("/api/supply/reservations/2/accept")
        client.post("/api/supply/reservations/1/issue")
        options = client.get("/api/supply/vouchers/2/options?exclude_batch_id=1").json()
        assert options["原条件"]["坡向"] == "陡坡"
        assert options["原条件"]["作业期起"] == "2026-11-30"
        # 陡坡地块开工早，12 月起的批次都不满足作业期，首选为空、候补有说明。
        assert options["首选"] is None
        assert all(item["不适原因"] for item in options["候补"])

        resp = client.post("/api/supply/reservations/2/replace", json={"batch_id": 2})
        assert resp.status_code == 400
        assert "作业期" in resp.json()["detail"]

        # 缓坡队签出后，按原条件仍能找到备选批次。
        flat_options = client.get("/api/supply/vouchers/1/options").json()
        assert flat_options["原条件"]["坡向"] == "缓坡"
        assert flat_options["首选"]["批次编号"] == "ZY-2026-002"

    def test_backup_choice_is_available_for_gentle_slope(self, client: TestClient):
        options = client.get("/api/supply/vouchers/1/options?exclude_batch_id=1").json()
        top = options["首选"]
        assert top["批次编号"] == "ZY-2026-002"
        chosen = client.post("/api/supply/vouchers/1/choice", json={"batch_id": top["批次ID"]})
        assert chosen.status_code == 200, chosen.text
        resp = client.post("/api/supply/reservations", json={
            "voucher_id": 1, "batch_id": top["批次ID"], "reason": "首选被陡坡队抢走后改选备选",
        })
        assert resp.status_code == 200, resp.text
        resp = client.post(f"/api/supply/reservations/{resp.json()['reservation']['id']}/accept")
        assert resp.status_code == 200
        resp = client.post(f"/api/supply/reservations/{resp.json()['reservation']['id']}/issue")
        assert resp.status_code == 200, resp.text
        assert resp.json()["reservation"]["status"] == "已签出"

    def test_accept_does_not_occupy_batch(self, client: TestClient):
        client.post("/api/supply/vouchers/1/choice", json={"batch_id": 2})
        resp = client.post("/api/supply/reservations", json={
            "voucher_id": 1, "batch_id": 2,
        })
        reservation_id = resp.json()["reservation"]["id"]
        client.post(f"/api/supply/reservations/{reservation_id}/accept")
        batch = client.get("/api/supply/batches/2").json()["batch"]
        assert batch["status"] == "可用"
        assert batch["实际占用申请ID"] is None


class TestRestorationAdjustment:
    def test_adjustment_requires_issued_batch(self, client: TestClient):
        resp = client.post("/api/supply/restoration-adjustments", json={
            "voucher_id": 1, "restoration_id": 3,
        })
        assert resp.status_code == 400
        assert "签出" in resp.json()["detail"]

    def test_adjustment_uses_approved_batch_and_keeps_condition(self, client: TestClient):
        client.post("/api/supply/reservations/1/accept")
        client.post("/api/supply/reservations/1/issue")
        plan = client.get("/api/supply/vouchers/1/restoration-plan").json()["plan"]
        assert plan["原条件"]["坡向"] == "缓坡"
        assert plan["实际获准批次"]["批次编号"] == "ZY-2026-001"

        resp = client.post("/api/supply/restoration-adjustments", json={
            "voucher_id": 1, "restoration_id": 3,
        })
        assert resp.status_code == 200, resp.text
        record = resp.json()["恢复记录"]
        assert record["status"] == "实施中"
        assert record["补种批次编号"] == "ZY-2026-001"
        assert record["补种原条件"]["坡向"] == "缓坡"
        assert "SF-2026-001" in record["备注说明"]

        detail = client.get("/api/restoration/3").json()
        assert detail["补种凭单编号"] == "SF-2026-001"
        assert detail["补种原条件"] == record["补种原条件"]


class TestVerificationAndTrace:
    def test_verify_explains_before_sign_out(self, client: TestClient):
        client.post("/api/supply/reservations/1/accept")
        client.post("/api/supply/reservations/2/accept")
        data = client.get("/api/supply/reservations/2/verify").json()
        assert data["可以签出"] is False
        checks = {item["检查项"]: item["结论"] for item in data["检查项"]}
        assert checks["批次适种判定"] == "符合"
        assert "LY-2026-001" in checks["受理顺序"]
        assert data["原条件"]["坡向"] == "陡坡"

        client.post("/api/supply/reservations/1/issue")
        data = client.get("/api/supply/reservations/2/verify").json()
        assert data["可以签出"] is False
        checks = {item["检查项"]: item["结论"] for item in data["检查项"]}
        assert checks["批次占用"] == "已签出"

    def test_refresh_reports_actual_availability_from_original_condition(self, client: TestClient):
        client.post("/api/supply/reservations/1/accept")
        client.post("/api/supply/reservations/2/accept")
        client.post("/api/supply/reservations/1/issue")

        # “刷新”后重新取凭单与可选批次：条件不变，但候选里不再有已签出的首选。
        trace = client.get("/api/supply/vouchers/2/trace").json()
        assert trace["原始条件"]["坡向"] == "陡坡"
        assert trace["原始条件"]["作业期起"] == "2026-11-30"
        assert trace["实际选择"]["批次编号"] == "ZY-2026-001"

        options = client.get("/api/supply/vouchers/2/options").json()
        assert options["原条件"] == trace["原始条件"]
        assert options["首选"] is None
        assert all(item["批次编号"] != "ZY-2026-001" for item in options["候补"])

        search = client.get("/api/supply/vouchers/2/search?page=1&size=5&record=false").json()
        assert all(item["批次编号"] != "ZY-2026-001" for item in search["items"])

    def test_waitlisted_sees_backup_after_refresh_for_gentle_slope(self, client: TestClient):
        client.post("/api/supply/reservations/1/accept")
        client.post("/api/supply/reservations/1/issue")
        trace = client.get("/api/supply/vouchers/1/trace").json()
        assert trace["实际选择"]["选择状态"] == "已签出"
        options = client.get("/api/supply/vouchers/1/options").json()
        assert options["首选"]["批次编号"] == "ZY-2026-002"
        assert options["原条件"]["面积"] == 6.0
