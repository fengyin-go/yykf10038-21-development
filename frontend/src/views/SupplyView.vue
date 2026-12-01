<template>
  <section class="page supply-page" data-testid="supply-page">
    <header class="page-head">
      <div>
        <h2>适种筛选与留用</h2>
        <p class="page-desc">
          施工队按坡向、面积和作业期登记适种筛选凭单，按凭单原条件检索候补种质批次；选中的批次向种质库办理留用，签出后由植被恢复办理补种调整。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-voucher-create" type="button" @click="openCreate">
          登记适种筛选凭单
        </button>
        <button class="btn" type="button" @click="reloadAll">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="supply-error">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" data-testid="supply-notice">{{ notice }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">可用批次</span>
        <strong class="stat-value">{{ dashboard.batch_by_status?.可用 ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已签出批次</span>
        <strong class="stat-value">{{ dashboard.batch_by_status?.已签出 ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已受理留用</span>
        <strong class="stat-value">{{ dashboard.reservation_by_status?.已受理 ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">候补申请</span>
        <strong class="stat-value">{{ dashboard.reservation_by_status?.候补 ?? 0 }}</strong>
      </article>
    </div>

    <form class="filter-bar" @submit.prevent="loadVoucherList">
      <label class="filter-item">
        <span>坡向</span>
        <input v-model="voucherFilters.坡向" data-testid="voucher-filter-坡向" placeholder="缓坡 / 陡坡" />
      </label>
      <label class="filter-item">
        <span>施工队</span>
        <input v-model="voucherFilters.施工队" data-testid="voucher-filter-施工队" placeholder="按施工队检索" />
      </label>
      <label class="filter-item">
        <span>地块名称</span>
        <input v-model="voucherFilters.地块名称" data-testid="voucher-filter-地块名称" placeholder="按地块检索" />
      </label>
      <button class="btn" data-testid="voucher-query" type="submit">查询</button>
      <button class="btn ghost" type="button" @click="resetVoucherFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th>凭单编号</th><th>施工队</th><th>地块名称</th><th>坡向</th><th>面积</th>
          <th>作业期</th><th>实际选择</th><th>状态</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="voucher in vouchers"
          :key="voucher.id"
          :data-testid="`voucher-row-${voucher.id}`"
        >
          <td>{{ voucher.凭单编号 }}</td>
          <td>{{ voucher.施工队 }}</td>
          <td>{{ voucher.地块名称 }}</td>
          <td>{{ voucher.坡向 }}</td>
          <td>{{ voucher.面积 }}亩</td>
          <td>{{ voucher.作业期起 }}~{{ voucher.作业期止 }}</td>
          <td>{{ voucher.实际选择批次编号 || '—' }}</td>
          <td>{{ voucher.status }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`voucher-open-${voucher.id}`" @click="selectVoucher(voucher.id)">
              查看筛选
            </button>
          </td>
        </tr>
        <tr v-if="!vouchers.length">
          <td colspan="9" class="empty-state">暂无适种筛选凭单，可先登记地块条件</td>
        </tr>
      </tbody>
    </table>

    <template v-if="activeVoucher">
      <section class="supply-panel" data-testid="voucher-detail">
        <header class="panel-head">
          <h3>凭单 {{ activeVoucher.凭单编号 }} · {{ activeVoucher.地块名称 }}</h3>
          <span class="panel-meta">
            {{ activeVoucher.坡向 }} · {{ activeVoucher.面积 }}亩 · {{ activeVoucher.作业期起 }}~{{ activeVoucher.作业期止 }}
          </span>
        </header>

        <p class="condition-line" data-testid="original-condition">
          原始条件（版本 {{ activeVoucher.条件版本 }}）：
          坡向 {{ activeVoucher.原始条件.坡向 }}，面积 {{ activeVoucher.原始条件.面积 }}亩，
          作业期 {{ activeVoucher.原始条件.作业期起 }}~{{ activeVoucher.原始条件.作业期止 }}
        </p>

        <div class="filter-bar">
          <label class="filter-item">
            <span>每页数量</span>
            <input v-model.number="searchSize" type="number" min="1" max="20" data-testid="search-size" />
          </label>
          <button class="btn" data-testid="search-batches" type="button" @click="runSearch(1)">按原条件检索</button>
          <button class="btn ghost" data-testid="prev-page" type="button" :disabled="searchPage <= 1" @click="runSearch(searchPage - 1)">
            上一页
          </button>
          <span class="panel-meta" data-testid="page-indicator">
            第 {{ searchPage }} / {{ searchPages }} 页，共 {{ searchTotal }} 个批次
          </span>
          <button class="btn ghost" data-testid="next-page" type="button" :disabled="searchPage >= searchPages" @click="runSearch(searchPage + 1)">
            下一页
          </button>
        </div>

        <table class="data-table">
          <thead>
            <tr>
              <th>批次编号</th><th>物种</th><th>适生坡向</th><th>适宜面积</th><th>批次作业期</th>
              <th>批次状态</th><th>搜索顺序等级</th><th>适种结论</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in searchItems" :key="item.批次ID" :data-testid="`batch-${item.批次编号}`">
              <td>{{ item.批次编号 }}</td>
              <td>{{ item.物种名称 }}</td>
              <td>{{ item.适生坡向 }}</td>
              <td>{{ item.适宜面积 }}亩</td>
              <td>{{ item.作业期起 }}~{{ item.作业期止 }}</td>
              <td>{{ item.批次状态 }}</td>
              <td>
                <span class="tag" :class="`tag-${item.等级}`" :data-testid="`level-${item.批次编号}`">{{ item.等级 }}</span>
              </td>
              <td>
                <span :class="item.适种结论 === '符合' ? '' : 'error-text'">{{ item.适种结论 }}</span>
                <div v-if="item.不适原因.length" class="reason-text">{{ item.不适原因.join('；') }}</div>
              </td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`choose-${item.批次编号}`" @click="pickBatch(item)">选择</button>
                <button class="link" type="button" :data-testid="`unfit-${item.批次编号}`" @click="explainUnfit(item)">说明不适种</button>
              </td>
            </tr>
            <tr v-if="!searchItems.length">
              <td colspan="9" class="empty-state">当前页没有候补批次，可返回上一页或调整检索条件</td>
            </tr>
          </tbody>
        </table>

        <div class="supply-actions">
          <label class="filter-item">
            <span>留用说明</span>
            <input v-model="reserveReason" data-testid="reserve-reason" placeholder="本次留用原因" />
          </label>
          <button
            class="btn primary"
            data-testid="request-reservation"
            type="button"
            :disabled="!activeVoucher.实际选择批次ID"
            @click="submitReservation"
          >
            用实际选择批次办理留用
          </button>
          <button class="btn" data-testid="load-options" type="button" @click="loadOptions">
            按原条件找替代批次
          </button>
        </div>

        <div v-if="options" class="options-box" data-testid="options-box">
          <p>
            原条件仍为：{{ options.原条件.坡向 }} / {{ options.原条件.面积 }}亩 /
            {{ options.原条件.作业期起 }}~{{ options.原条件.作业期止 }}
          </p>
          <p data-testid="option-primary">
            首选：<template v-if="options.首选">{{ options.首选.批次编号 }}（{{ options.首选.物种名称 }}）</template>
            <template v-else>无满足原条件的首选批次，可看备选或等补货</template>
          </p>
          <p data-testid="option-backups">
            备选：{{ options.备选.length ? options.备选.map((item: any) => item.批次编号).join('、') : '暂无' }}
          </p>
          <p data-testid="option-candidates">
            候补：{{ options.候补.length ? options.候补.map((item: any) => `${item.批次编号}（${item.不适原因[0] ?? '需复核'}）`).join('；') : '暂无' }}
          </p>
        </div>

        <div class="trace-grid">
          <div>
            <h4>已看批次</h4>
            <table class="data-table">
              <thead><tr><th>批次编号</th><th>等级</th><th>首次页码</th><th>最近页码</th></tr></thead>
              <tbody>
                <tr v-for="item in activeVoucher.已看批次" :key="item.批次ID" :data-testid="`seen-${item.批次编号}`">
                  <td>{{ item.批次编号 }}</td><td>{{ item.等级 }}</td>
                  <td>{{ item.首次页码 }}</td><td>{{ item.最近页码 }}</td>
                </tr>
                <tr v-if="!activeVoucher.已看批次.length"><td colspan="4" class="empty-state">尚未翻页查看</td></tr>
              </tbody>
            </table>
          </div>
          <div>
            <h4>翻页记录</h4>
            <table class="data-table">
              <thead><tr><th>页码</th><th>每页数量</th><th>本页批次</th><th>条件版本</th></tr></thead>
              <tbody>
                <tr v-for="record in activeVoucher.翻页记录" :key="`${record.页码}-${record.每页数量}`">
                  <td>{{ record.页码 }}</td><td>{{ record.每页数量 }}</td>
                  <td>{{ record.批次IDs.join('、') }}</td><td>{{ record.条件版本 }}</td>
                </tr>
                <tr v-if="!activeVoucher.翻页记录.length"><td colspan="4" class="empty-state">尚无翻页记录</td></tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="activeVoucher.不适用说明.length">
          <h4>不适用说明（不能用于正式补种）</h4>
          <ul class="unfit-list">
            <li v-for="item in activeVoucher.不适用说明" :key="item.批次ID" :data-testid="`unfit-note-${item.批次编号}`">
              {{ item.批次编号 }}：{{ item.原因 }}<span class="panel-meta">（系统判定：{{ item.系统判定.join('；') || '条件相符' }}）</span>
            </li>
          </ul>
        </div>

        <div v-if="verification" class="options-box" data-testid="verify-box">
          <p>种质保存按凭单「{{ verification.凭单.凭单编号 }}」核验 {{ verification.留用申请.编号 }}：
            {{ verification.可以签出 ? '可以签出' : '暂不能签出' }}</p>
          <ul class="unfit-list">
            <li v-for="item in verification.检查项" :key="item.检查项">
              {{ item.检查项 }}：{{ item.结论 }}<span class="panel-meta">{{ item.说明 ? `（${item.说明}）` : '' }}</span>
            </li>
          </ul>
        </div>

        <h4>留用申请</h4>
        <table class="data-table">
          <thead>
            <tr><th>申请编号</th><th>批次</th><th>等级</th><th>状态</th><th>受理序号</th><th>核验结果</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="reservation in reservations" :key="reservation.id" :data-testid="`reservation-${reservation.编号}`">
              <td>{{ reservation.编号 }}</td>
              <td>{{ reservation.批次编号 }}</td>
              <td>{{ reservation.申请等级 }}</td>
              <td>{{ reservation.status }}</td>
              <td>{{ reservation.受理序号 ?? '—' }}</td>
              <td>
                <template v-if="reservation.核验状态">{{ reservation.核验状态 }}：{{ reservation.核验说明 }}</template>
                <template v-else>等待受理</template>
              </td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`verify-${reservation.编号}`" @click="verify(reservation)">核验</button>
                <button class="link" type="button" :data-testid="`accept-${reservation.编号}`" @click="accept(reservation)">受理</button>
                <button class="link" type="button" :data-testid="`issue-${reservation.编号}`" @click="issue(reservation)">签出</button>
                <button class="link" type="button" :data-testid="`replace-${reservation.编号}`" @click="replaceWithTopOption(reservation)">改选备选</button>
              </td>
            </tr>
            <tr v-if="!reservations.length"><td colspan="7" class="empty-state">该凭单还没有留用申请</td></tr>
          </tbody>
        </table>

        <div class="supply-actions">
          <label class="filter-item">
            <span>恢复记录 ID</span>
            <input v-model.number="restorationId" type="number" min="1" data-testid="restoration-id" />
          </label>
          <button class="btn" data-testid="load-plan" type="button" @click="loadPlan">核对实际获准批次</button>
          <button class="btn primary" data-testid="apply-adjustment" type="button" :disabled="!plan" @click="applyAdjustment">
            办理补种调整
          </button>
        </div>
        <div v-if="plan" class="options-box" data-testid="plan-box">
          <p>实际获准批次：{{ plan.实际获准批次.批次编号 }}（{{ plan.实际获准批次.物种名称 }}）</p>
          <p>原筛选条件：{{ plan.原条件.坡向 }} / {{ plan.原条件.面积 }}亩 / {{ plan.原条件.作业期起 }}~{{ plan.原条件.作业期止 }}</p>
          <p>不能用于正式补种的批次：{{ plan.不能用于正式补种.length ? plan.不能用于正式补种.map((item: any) => item.批次编号).join('、') : '无' }}</p>
        </div>
      </section>
    </template>

    <div v-if="showCreate" class="modal-backdrop" data-testid="voucher-create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记适种筛选凭单</h3>
        <label class="create-field">
          <span>施工队</span>
          <input v-model="createValues.施工队" data-testid="create-施工队" required />
        </label>
        <label class="create-field">
          <span>地块名称</span>
          <input v-model="createValues.地块名称" data-testid="create-地块名称" required />
        </label>
        <label class="create-field">
          <span>坡向</span>
          <input v-model="createValues.坡向" data-testid="create-坡向" placeholder="缓坡 / 陡坡" required />
        </label>
        <label class="create-field">
          <span>面积（亩）</span>
          <input v-model="createValues.面积" data-testid="create-面积" type="number" min="0.1" step="0.1" required />
        </label>
        <label class="create-field">
          <span>作业期起</span>
          <input v-model="createValues.作业期起" data-testid="create-作业期起" type="date" required />
        </label>
        <label class="create-field">
          <span>作业期止</span>
          <input v-model="createValues.作业期止" data-testid="create-作业期止" type="date" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-voucher" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  acceptReservation,
  applyRestorationAdjustment,
  chooseBatch,
  createSupplyVoucher,
  issueReservation,
  loadReservations,
  loadRestorationPlan,
  loadSupplyDashboard,
  loadVoucherOptions,
  loadVouchers,
  markBatchUnfit,
  replaceReservation,
  requestReservation,
  searchVoucherBatches,
  traceVoucher,
  verifyReservation,
} from '@/api/backend-service'

const dashboard = ref<Record<string, any>>({})
const vouchers = ref<any[]>([])
const voucherFilters = reactive({ 坡向: '', 施工队: '', 地块名称: '' })
const activeVoucher = ref<any>(null)
const searchItems = ref<any[]>([])
const searchPage = ref(1)
const searchPages = ref(1)
const searchTotal = ref(0)
const searchSize = ref(1)
const reservations = ref<any[]>([])
const options = ref<any>(null)
const plan = ref<any>(null)
const verification = ref<any>(null)
const reserveReason = ref('')
const restorationId = ref(3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = reactive({ 施工队: '', 地块名称: '', 坡向: '', 面积: '', 作业期起: '', 作业期止: '' })
const errorMessage = ref('')
const notice = ref('')

function fail(error: unknown) {
  errorMessage.value = error instanceof Error ? error.message : '操作失败'
}

async function reloadAll() {
  await Promise.all([loadVoucherList(), refreshDashboard()])
  if (activeVoucher.value) await selectVoucher(activeVoucher.value.id)
}

async function refreshDashboard() {
  try {
    const payload = await loadSupplyDashboard()
    dashboard.value = payload.dashboard
  } catch (error) {
    fail(error)
  }
}

async function loadVoucherList() {
  errorMessage.value = ''
  try {
    const payload = await loadVouchers({
      坡向: voucherFilters.坡向,
      施工队: voucherFilters.施工队,
      地块名称: voucherFilters.地块名称,
    })
    vouchers.value = payload.items
  } catch (error) {
    fail(error)
  }
}

function resetVoucherFilters() {
  voucherFilters.坡向 = ''
  voucherFilters.施工队 = ''
  voucherFilters.地块名称 = ''
  void loadVoucherList()
}

async function selectVoucher(voucherId: number) {
  errorMessage.value = ''
  options.value = null
  plan.value = null
  try {
    const trace = await traceVoucher(voucherId)
    activeVoucher.value = trace.凭单
    reservations.value = trace.留用申请
    await runSearch(1)
  } catch (error) {
    fail(error)
  }
}

async function runSearch(page: number) {
  if (!activeVoucher.value) return
  errorMessage.value = ''
  try {
    const payload = await searchVoucherBatches(activeVoucher.value.id, page, searchSize.value)
    searchItems.value = payload.items
    searchPage.value = payload.page
    searchPages.value = payload.pages
    searchTotal.value = payload.total
    // 检索返回的凭单条件与已看记录同步刷新，翻页后仍可追查。
    activeVoucher.value = { ...activeVoucher.value, 原始条件: payload.原始条件, 已看批次: payload.已看批次, 翻页记录: payload.翻页记录 }
  } catch (error) {
    fail(error)
  }
}

async function pickBatch(item: any) {
  errorMessage.value = ''
  try {
    const result = await chooseBatch(activeVoucher.value.id, item.批次ID)
    notice.value = result.message
    await selectVoucher(activeVoucher.value.id)
    await refreshDashboard()
  } catch (error) {
    fail(error)
  }
}

async function explainUnfit(item: any) {
  const reason = window.prompt(
    `说明批次 ${item.批次编号} 为什么不符合本地块适种条件`,
    item.不适原因.join('；') || '坡向、面积或作业期不匹配',
  )
  if (!reason) return
  errorMessage.value = ''
  try {
    const result = await markBatchUnfit(activeVoucher.value.id, item.批次ID, reason)
    notice.value = result.message
    await selectVoucher(activeVoucher.value.id)
  } catch (error) {
    fail(error)
  }
}

async function submitReservation() {
  errorMessage.value = ''
  try {
    const result = await requestReservation(
      activeVoucher.value.id,
      activeVoucher.value.实际选择批次ID,
      reserveReason.value,
    )
    notice.value = result.message
    await selectVoucher(activeVoucher.value.id)
    await refreshDashboard()
  } catch (error) {
    fail(error)
  }
}

async function verify(reservation: any) {
  errorMessage.value = ''
  try {
    const result = await verifyReservation(reservation.id)
    notice.value = result.message
    verification.value = result
  } catch (error) {
    fail(error)
  }
}

async function accept(reservation: any) {
  errorMessage.value = ''
  try {
    const result = await acceptReservation(reservation.id)
    notice.value = result.message
    await selectVoucher(activeVoucher.value.id)
    await refreshDashboard()
  } catch (error) {
    fail(error)
  }
}

async function issue(reservation: any) {
  errorMessage.value = ''
  try {
    const result = await issueReservation(reservation.id)
    notice.value = result.message
    await selectVoucher(activeVoucher.value.id)
    await refreshDashboard()
  } catch (error) {
    fail(error)
  }
}

async function loadOptions() {
  errorMessage.value = ''
  try {
    options.value = await loadVoucherOptions(
      activeVoucher.value.id,
      activeVoucher.value.实际选择批次ID ?? undefined,
    )
  } catch (error) {
    fail(error)
  }
}

async function replaceWithTopOption(reservation: any) {
  errorMessage.value = ''
  try {
    const current = await loadVoucherOptions(
      activeVoucher.value.id,
      activeVoucher.value.实际选择批次ID ?? undefined,
    )
    options.value = current
    const target = current.首选 ?? current.备选[0]
    if (!target) throw new Error('原条件下没有可改选的备选批次，需要等补货')
    const result = await replaceReservation(reservation.id, target.批次ID)
    notice.value = result.message
    await selectVoucher(activeVoucher.value.id)
    await refreshDashboard()
  } catch (error) {
    fail(error)
  }
}

async function loadPlan() {
  errorMessage.value = ''
  try {
    const payload = await loadRestorationPlan(activeVoucher.value.id)
    plan.value = payload.plan
  } catch (error) {
    fail(error)
  }
}

async function applyAdjustment() {
  errorMessage.value = ''
  try {
    const result = await applyRestorationAdjustment(activeVoucher.value.id, restorationId.value)
    notice.value = result.message
  } catch (error) {
    fail(error)
  }
}

function openCreate() {
  Object.assign(createValues, { 施工队: '', 地块名称: '', 坡向: '', 面积: '', 作业期起: '', 作业期止: '' })
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createSupplyVoucher({ ...createValues, 面积: Number(createValues.面积) })
    notice.value = result.message
    showCreate.value = false
    await loadVoucherList()
    await selectVoucher(result.voucher.id)
  } catch (error) {
    fail(error)
  } finally {
    creating.value = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.supply-panel {
  margin-top: 20px;
  padding: 16px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
}
.panel-head h3 { margin: 0 0 4px; }
.panel-meta { color: var(--muted); font-size: 12px; }
.condition-line {
  background: #f1f5fb;
  border-left: 3px solid var(--brand);
  padding: 8px 10px;
  font-size: 13px;
}
.supply-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
  margin: 12px 0;
}
.trace-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
  margin: 12px 0;
}
.trace-grid h4, .supply-panel h4 { margin: 12px 0 6px; font-size: 14px; }
.reason-text { color: #b45309; font-size: 12px; margin-top: 2px; }
.options-box {
  background: #fafbfc;
  border: 1px dashed var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 13px;
  margin-bottom: 8px;
}
.options-box p { margin: 4px 0; }
.unfit-list { font-size: 13px; padding-left: 18px; }
.notice-text { color: #0f7b3f; }
.tag { padding: 1px 8px; border-radius: 10px; font-size: 12px; background: #e2e8f0; }
.tag-首选 { background: #dbeafe; color: #1d4ed8; }
.tag-备选 { background: #dcfce7; color: #15803d; }
.tag-候补 { background: #fef3c7; color: #92400e; }
</style>
