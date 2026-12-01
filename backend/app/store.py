"""内存数据仓库：给每个业务模块准备一份可筛选、可流转的示例数据。

真实项目里这里会换成数据库访问层；当前实现只依赖标准库，保证克隆下来就能起。
支持跨模块关联查询方法。
"""
from __future__ import annotations

from typing import Any

from app.seed import SEED_ROWS
from app.supply_data import SUPPLY_SEED_ROWS


class Store:
    def __init__(self) -> None:
        self._tables: dict[str, list[dict[str, Any]]] = {}
        self._aux_tables: dict[str, list[dict[str, Any]]] = {}
        self.reset_all()

    def module_names(self) -> list[str]:
        return sorted(self._tables)

    def aux_rows(self, name: str) -> list[dict[str, Any]]:
        """内部协同表：批次、凭单、留用申请，供跨模块业务编排读写。"""
        return self._aux_tables.setdefault(name, [])

    def reset_aux(self) -> None:
        """恢复协同表到示例数据，测试之间共享同一个 store 时使用。"""
        self._aux_tables = {
            name: [_deep_copy(row) for row in rows]
            for name, rows in SUPPLY_SEED_ROWS.items()
        }

    def reset_all(self) -> None:
        """恢复全部示例数据：主业务表按基础种子，协同表额外加载适种与留用数据。"""
        self._tables = {
            name: [_deep_copy(row) for row in rows] for name, rows in SEED_ROWS.items()
        }
        self.reset_aux()

    def rows(self, module: str) -> list[dict[str, Any]]:
        return self._tables.setdefault(module, [])

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        for row in self.rows(module):
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def find_by_field(self, module: str, field: str, value: Any) -> list[dict[str, Any]]:
        """按指定字段值查找模块内的记录列表。"""
        results: list[dict[str, Any]] = []
        for row in self.rows(module):
            if row.get(field) == value:
                results.append(row)
        return results

    def cross_linked(
        self,
        source_module: str,
        source_id: int,
        target_module: str,
        link_field: str,
    ) -> list[dict[str, Any]]:
        """跨模块联结查询：给定源模块的源记录ID，在目标模块中查找link_field匹配的记录。"""
        results: list[dict[str, Any]] = []
        for row in self.rows(target_module):
            if row.get(link_field) == source_id:
                results.append(row)
        return results

    def cross_aggregate(
        self,
        modules: list[str],
        status_field: str | None = None,
    ) -> dict[str, dict[str, int]]:
        """跨模块聚合统计：对多个模块按状态(或总计数)汇总。"""
        result: dict[str, dict[str, int]] = {}
        for mod in modules:
            rows = self.rows(mod)
            if status_field:
                by_status: dict[str, int] = {}
                for row in rows:
                    st = str(row.get(status_field, ""))
                    by_status[st] = by_status.get(st, 0) + 1
                result[mod] = by_status
            else:
                result[mod] = {"total": len(rows)}
        return result

    def overview(self) -> dict[str, object]:
        modules: list[dict[str, object]] = []
        for name in self.module_names():
            rows = self.rows(name)
            modules.append({
                "name": name,
                "created": len(rows),
                "pending": sum(1 for row in rows if row.get("pending")),
                "abnormal": sum(1 for row in rows if row.get("abnormal")),
            })
        cards = [
            {"label": "业务模块", "value": len(modules)},
            {"label": "今日新增", "value": sum(int(item["created"]) for item in modules)},
            {"label": "待处理", "value": sum(int(item["pending"]) for item in modules)},
            {"label": "异常量", "value": sum(int(item["abnormal"]) for item in modules)},
        ]
        return {"cards": cards, "modules": modules}


def _deep_copy(value: Any) -> Any:
    """协同表里含有嵌套条件与查看记录，复制时不能只拷一层。"""
    if isinstance(value, dict):
        return {key: _deep_copy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_deep_copy(item) for item in value]
    return value


store = Store()