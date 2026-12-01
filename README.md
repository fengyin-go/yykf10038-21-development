# 生态巡护协同台

保护站、巡护员和管理局协同记录巡护路线、上报动植物观测、跟踪违法线索、评估栖息地变化并进行年度统计归档。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 巡护路线 | `patrol_route` | 路线 | 路线名称、覆盖区域、路线长度 |
| 物种观测 | `observation` | 观测记录 | 观测物种、观测数量、发现位置 |
| 违法线索 | `illegal_clue` | 线索 | 线索编号、违法类型、发现地点 |
| 栖息地评估 | `habitat` | 评估记录 | 评估区域、植被覆盖率、水源情况 |
| 红外相机 | `camera_trap` | 相机 | 相机编号、安装位置、安装日期 |
| 样本采集 | `sample` | 样本 | 样本编号、样本类型、采集地点 |
| 突发事件 | `incident` | 事件 | 事件类型、发生地点、发生时间 |
| 社区共管 | `community` | 共管记录 | 社区名称、共管区域、共管事项 |
| 装备管理 | `equipment` | 装备 | 装备名称、型号规格、配备人员 |
| 培训管理 | `training` | 培训记录 | 培训主题、培训对象、培训日期 |
| 气象记录 | `meteorology` | 气象数据 | 记录站点、气温、降水量 |
| 防火监测 | `fire_prevention` | 监测记录 | 监测区域、监测方式、火险等级 |
| 访客管理 | `tourism` | 访客 | 访客姓名、到访日期、到访区域 |
| 科研合作 | `research` | 合作项目 | 项目名称、合作单位、研究方向 |
| 种质保存 | `seed_bank` | 保存记录 | 物种名称、采集地点、采集数量 |
| 资金使用 | `funding` | 资金单 | 资金编号、资金来源、拨付金额 |
| 年度报告 | `report` | 报告 | 报告年份、报告类型、报告内容 |
| 志愿者管理 | `volunteer` | 志愿者 | 姓名、专业背景、服务领域 |
| 疫病监测 | `disease` | 监测记录 | 监测物种、疑似症状、样本送检 |
| 植被恢复 | `restoration` | 恢复记录 | 恢复区域、恢复面积、种植物种 |

## 适种筛选与留用协同（植被恢复 ⇄ 种质保存）

植被恢复补种不再直接翻种质清单：施工队先按坡向、面积、作业期登记**适种筛选凭单**，
凭单保留原始条件；再按原条件检索候补种质批次，翻页查看、记录实际选择，
最后向种质库提交**留用申请**。同一批候补种质只有一份，签出时只允许一笔申请实际占用。

页面：前端导航「适种筛选与留用」（`/supply`），后端前缀 `/api/supply`。

关键规则：

- 凭单的 `原始条件`、`条件版本`不作改写；每次检索都从原条件出发，
  批次后续被签出、冻结只影响排序结果和候选范围，不会丢掉原条件。
- 检索结果按「首选 / 备选 / 候补」标注搜索顺序：第一页第一条为**首选**；
  适种但排序靠后的为**备选**；坡向、面积或作业期不满足的为**候补**并给出原因。
  首选对缓坡地块同样有效，备选可用于第一块缓坡；陡坡地块本周刚开工，
  作业期从开工日起算，只覆盖 12 月中旬起的批次只能做候补。
- 候选里每个批次都带 `适种结论` 与 `不适原因`；施工队可对不适用批次**说明原因**，
  登记后该批次在凭单内不能作为实际选择、不能办理留用、不能进入正式补种。
- 留用申请可多笔排队：受理（`accept`）只登记排队序号，不占用批次；
  签出（`issue`）在锁内重新核验凭单原条件与批次状态，只有第一笔通过核验的申请能实际占用，
  其余转为**候补**，可改选备选批次（`replace`）或等补货。
- 种质保存可用 `GET /api/supply/reservations/{id}/verify` 按凭单核验留用，只读不改状态。
- 植被恢复通过 `POST /api/supply/restoration-adjustments` 按实际签出的批次办理补种调整，
  补种批次、凭单编号和原筛选条件一起写回恢复记录，可随时找回。

主要接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/supply/batches` | 候补种质批次清单 |
| GET | `/api/supply/batches/{id}/availability` | 核对批次实际占用与排队情况 |
| POST | `/api/supply/vouchers` | 登记适种筛选凭单 |
| GET | `/api/supply/vouchers/{id}/search?page=&size=` | 按原条件检索并翻页留痕 |
| POST | `/api/supply/vouchers/{id}/choice` | 记录实际选择 |
| POST | `/api/supply/vouchers/{id}/unfit` | 登记不适用原因 |
| GET | `/api/supply/vouchers/{id}/trace` | 原条件、翻页、已看批次、实际选择、留用进展 |
| GET | `/api/supply/vouchers/{id}/options` | 按原条件找首选/备选/候补替代批次 |
| POST | `/api/supply/reservations` | 提交留用申请 |
| POST | `/api/supply/reservations/{id}/accept` | 种质库受理（排队，不占用） |
| POST | `/api/supply/reservations/{id}/issue` | 种质库签出（唯一占用） |
| GET | `/api/supply/reservations/{id}/verify` | 按凭单核验本次留用 |
| POST | `/api/supply/reservations/{id}/replace` | 候补后改选备选批次 |
| GET | `/api/supply/vouchers/{id}/restoration-plan` | 植被恢复核对实际获准批次 |
| POST | `/api/supply/restoration-adjustments` | 按获准批次办理补种调整 |
| GET | `/api/supply/dashboard` | 适配筛选与留用协同看板 |

协同数据（`seed_batch`、`seed_fit_voucher`、`seed_reservation`）放在
`backend/app/supply_data.py`，由 `Store` 作为内部表加载，不计入 20 个基础业务模块。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个业务模块的领域逻辑位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
