import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// --- 跨模块联动 API ---

export async function loadCrossDashboard(): Promise<any> {
  const response = await request('/api/cross/dashboard')
  if (!response.ok) throw new Error('跨模块看板读取失败')
  return await response.json()
}

export async function loadRouteObservations(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/observations`)
  if (!response.ok) throw new Error('路线关联观测加载失败')
  return await response.json()
}

export async function loadRouteIllegalClues(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/illegal-clues`)
  if (!response.ok) throw new Error('路线关联线索加载失败')
  return await response.json()
}

export async function loadReportSummary(reportId: number): Promise<any> {
  const response = await request(`/api/cross/report/${reportId}/summary`)
  if (!response.ok) throw new Error('报告汇总加载失败')
  return await response.json()
}

// --- 适种筛选与留用 ---

async function supplyJson(path: string, init?: RequestInit): Promise<any> {
  const response = await request(`/api/supply${path}`, init)
  const payload = await response.json()
  if (!response.ok) throw new Error(payload.detail ?? payload.message ?? '适种筛选接口返回异常')
  return payload
}

export async function loadSupplyDashboard(): Promise<any> {
  return await supplyJson('/dashboard')
}

export async function loadBatches(): Promise<any> {
  return await supplyJson('/batches?size=200')
}

export async function loadVouchers(filters: Record<string, string> = {}): Promise<any> {
  const query = new URLSearchParams(filters).toString()
  return await supplyJson(`/vouchers?${query}`)
}

export async function createSupplyVoucher(values: Record<string, string | number>): Promise<any> {
  return await supplyJson('/vouchers', { method: 'POST', body: JSON.stringify({ values }) })
}

export async function searchVoucherBatches(
  voucherId: number,
  page: number,
  size: number,
): Promise<any> {
  return await supplyJson(`/vouchers/${voucherId}/search?page=${page}&size=${size}`)
}

export async function traceVoucher(voucherId: number): Promise<any> {
  return await supplyJson(`/vouchers/${voucherId}/trace`)
}

export async function loadVoucherOptions(voucherId: number, excludeBatchId?: number): Promise<any> {
  const suffix = excludeBatchId ? `?exclude_batch_id=${excludeBatchId}` : ''
  return await supplyJson(`/vouchers/${voucherId}/options${suffix}`)
}

export async function chooseBatch(voucherId: number, batchId: number): Promise<any> {
  return await supplyJson(`/vouchers/${voucherId}/choice`, {
    method: 'POST',
    body: JSON.stringify({ batch_id: batchId }),
  })
}

export async function markBatchUnfit(
  voucherId: number,
  batchId: number,
  reason: string,
): Promise<any> {
  return await supplyJson(`/vouchers/${voucherId}/unfit`, {
    method: 'POST',
    body: JSON.stringify({ batch_id: batchId, reason }),
  })
}

export async function loadReservations(voucherId: number): Promise<any> {
  return await supplyJson(`/reservations?voucher_id=${voucherId}`)
}

export async function requestReservation(
  voucherId: number,
  batchId: number,
  reason: string,
): Promise<any> {
  return await supplyJson('/reservations', {
    method: 'POST',
    body: JSON.stringify({ voucher_id: voucherId, batch_id: batchId, reason }),
  })
}

export async function acceptReservation(reservationId: number): Promise<any> {
  return await supplyJson(`/reservations/${reservationId}/accept`, { method: 'POST' })
}

export async function verifyReservation(reservationId: number): Promise<any> {
  return await supplyJson(`/reservations/${reservationId}/verify`)
}

export async function issueReservation(reservationId: number): Promise<any> {
  return await supplyJson(`/reservations/${reservationId}/issue`, { method: 'POST' })
}

export async function replaceReservation(reservationId: number, batchId: number): Promise<any> {
  return await supplyJson(`/reservations/${reservationId}/replace`, {
    method: 'POST',
    body: JSON.stringify({ batch_id: batchId }),
  })
}

export async function loadBatchAvailability(batchId: number): Promise<any> {
  return await supplyJson(`/batches/${batchId}/availability`)
}

export async function loadRestorationPlan(voucherId: number): Promise<any> {
  return await supplyJson(`/vouchers/${voucherId}/restoration-plan`)
}

export async function applyRestorationAdjustment(
  voucherId: number,
  restorationId: number,
): Promise<any> {
  return await supplyJson('/restoration-adjustments', {
    method: 'POST',
    body: JSON.stringify({ voucher_id: voucherId, restoration_id: restorationId }),
  })
}
