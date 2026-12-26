<template>
  <div class="monitor">
    <!-- 实时数字 -->
    <el-card shadow="never" class="block">
      <template #header>
        <div class="block-head">
          <span>实时概况</span>
          <span class="updated">
            每 3 秒自动刷新 · 最后更新 {{ 更新时间 || '-' }}
          </span>
        </div>
      </template>
      <div class="cards">
        <div v-for="item in 实时卡片" :key="item.label" class="stat">
          <div class="stat-label">{{ item.label }}</div>
          <div class="stat-value">
            {{ item.value }}<span class="stat-unit">{{ item.unit }}</span>
          </div>
          <div v-if="item.extra" class="stat-extra">{{ item.extra }}</div>
        </div>
      </div>
    </el-card>

    <!-- 近 7 天趋势 -->
    <el-card shadow="never" class="block">
      <template #header>
        <div class="block-head">
          <span>近 7 天请求量与日活</span>
          <div class="legend">
            <span class="dot dot-req"></span>请求量
            <span class="dot dot-dau"></span>日活
          </div>
        </div>
      </template>
      <div class="chart">
        <div v-for="day in data.days" :key="day.day" class="chart-col">
          <div class="bars">
            <div
              class="bar bar-req"
              :style="{ height: 高度(day.requests, 最大请求) + '%' }"
              :title="`${day.day} 请求 ${day.requests}`"
            ></div>
            <div
              class="bar bar-dau"
              :style="{ height: 高度(day.dau, 最大日活) + '%' }"
              :title="`${day.day} 日活 ${day.dau}`"
            ></div>
          </div>
          <div class="chart-value">{{ day.requests }} / {{ day.dau }}</div>
          <div class="chart-day">{{ day.day.slice(5) }}</div>
        </div>
        <el-empty v-if="!data.days.length" description="还没有统计数据" :image-size="60" />
      </div>
    </el-card>

    <!-- 接口排行 -->
    <el-card shadow="never" class="block">
      <template #header>
        <div class="block-head">
          <span>接口调用（按次数排序）</span>
          <div class="head-actions">
            <el-button size="small" :loading="导出中" @click="handleExport('endpoints')">
              导出 CSV
            </el-button>
            <el-select
              v-model="选择日"
              size="small"
              style="width: 150px"
              @change="load"
            >
              <el-option label="今天" value="" />
              <el-option
                v-for="day in 历史日期"
                :key="day"
                :label="day"
                :value="day"
              />
            </el-select>
          </div>
        </div>
      </template>
      <el-table :data="data.endpoints" border stripe size="small" empty-text="这天没有调用记录">
        <el-table-column prop="path" label="接口" min-width="260" />
        <el-table-column prop="count" label="调用次数" width="110" align="right" />
        <el-table-column label="平均耗时" width="120" align="right">
          <template #default="{ row }">{{ row.avgMs }} ms</template>
        </el-table-column>
        <el-table-column label="错误数" width="100" align="right">
          <template #default="{ row }">
            <span :class="{ danger: row.errors > 0 }">{{ row.errors }}</span>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 历史每天的数据 -->
    <el-card shadow="never" class="block">
      <template #header>
        <div class="block-head">
          <span>每日历史（最近 30 天，存在数据库里）</span>
          <el-button size="small" :loading="导出中" @click="handleExport('daily')">
            导出 CSV
          </el-button>
        </div>
      </template>
      <el-table :data="历史倒序" border stripe size="small" empty-text="还没有历史数据">
        <el-table-column prop="day" label="日期" width="130" />
        <el-table-column prop="requests" label="请求量" align="right" />
        <el-table-column prop="dau" label="日活" align="right" />
        <el-table-column label="错误数" align="right">
          <template #default="{ row }">
            <span :class="{ danger: row.errors > 0 }">{{ row.errors }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="peak_online" label="在线峰值" align="right" />
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { fetchOverview, exportMonitor } from '../api/monitor'

const 更新时间 = ref('')
const 选择日 = ref('')
const data = reactive({
  day: '',
  today: '',
  online: 0,
  onlinePlayers: 0,
  onlineAdmins: 0,
  concurrent: 0,
  wsConnections: 0,
  qps: 0,
  requestsToday: 0,
  errorsToday: 0,
  dau: 0,
  peakOnline: 0,
  avgMs: 0,
  p95Ms: 0,
  uptimeSeconds: 0,
  endpoints: [],
  days: [],
  history: [],
})

// 历史日期（不含今天，今天用「今天」这个选项）
const 历史日期 = computed(() =>
  data.history
    .map((d) => d.day)
    .filter((d) => d !== data.today)
    .reverse(),
)
const 历史倒序 = computed(() => [...data.history].reverse())

let timer = null

const 运行时长 = computed(() => {
  const 秒 = data.uptimeSeconds
  const 时 = Math.floor(秒 / 3600)
  const 分 = Math.floor((秒 % 3600) / 60)
  return 时 ? `${时} 小时 ${分} 分` : `${分} 分`
})

const 实时卡片 = computed(() => {
  const 在线明细 = `选手 ${data.onlinePlayers} · 管理员 ${data.onlineAdmins}`
  return [
    { label: '当前在线', value: data.online, unit: ' 人', extra: 在线明细 },
    { label: '并发请求', value: data.concurrent, unit: ' 个', extra: '正在处理中的请求' },
    { label: 'QPS', value: data.qps, unit: ' /s', extra: '最近 60 秒' },
    { label: '今日请求量', value: data.requestsToday, unit: ' 次', extra: `错误 ${data.errorsToday} 次` },
    { label: '今日活跃用户', value: data.dau, unit: ' 人', extra: `在线峰值 ${data.peakOnline} 人` },
    { label: 'WebSocket', value: data.wsConnections, unit: ' 条', extra: '实时行情/排名长连接' },
    { label: '平均响应', value: data.avgMs, unit: ' ms', extra: `P95 ${data.p95Ms} ms` },
    { label: '已运行', value: 运行时长.value, unit: '', extra: '本次服务启动至今' },
  ]
})

const 最大请求 = computed(() =>
  Math.max(1, ...data.days.map((d) => d.requests)),
)
const 最大日活 = computed(() => Math.max(1, ...data.days.map((d) => d.dau)))

function 高度(值, 上限) {
  if (!值) return 0
  return Math.max(4, Math.round((值 / 上限) * 100))
}

async function load() {
  try {
    const res = await fetchOverview(选择日.value || undefined)
    Object.assign(data, res)
    更新时间.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  } catch {
    /* 请求拦截器已提示 */
  }
}

function 可见时才刷新() {
  if (document.hidden) return
  load()
}

const 导出中 = ref(false)

async function handleExport(kind) {
  导出中.value = true
  try {
    const blob = await exportMonitor(kind, kind === 'endpoints' ? 选择日.value : '')
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download =
      kind === 'daily'
        ? '监控-每日汇总.csv'
        : `监控-接口明细-${选择日.value || data.today}.csv`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('已导出')
  } finally {
    导出中.value = false
  }
}

onMounted(() => {
  load()
  timer = setInterval(可见时才刷新, 3000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.monitor {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
}

.updated {
  font-size: 12px;
  font-weight: 400;
  color: #909399;
}

.head-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px;
}

.stat {
  padding: 14px 16px;
  background: #fafafa;
  border: 1px solid #ebeef5;
  border-radius: 8px;
}

.stat-label {
  font-size: 13px;
  color: #909399;
}

.stat-value {
  margin-top: 6px;
  font-size: 26px;
  font-weight: 600;
  color: #303133;
}

.stat-unit {
  margin-left: 2px;
  font-size: 13px;
  font-weight: 400;
  color: #909399;
}

.stat-extra {
  margin-top: 4px;
  font-size: 12px;
  color: #b1b3b8;
}

.legend {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 400;
  color: #909399;
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}

.dot-req {
  background: #409eff;
}

.dot-dau {
  margin-left: 8px;
  background: #67c23a;
}

.chart {
  display: flex;
  align-items: flex-end;
  gap: 18px;
  height: 200px;
  padding: 8px 4px 0;
}

.chart-col {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  height: 100%;
}

.bars {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  gap: 5px;
  width: 100%;
  height: 100%;
}

.bar {
  width: 16px;
  border-radius: 3px 3px 0 0;
  transition: height 0.3s;
}

.bar-req {
  background: #409eff;
}

.bar-dau {
  background: #67c23a;
}

.chart-value {
  margin-top: 6px;
  font-size: 12px;
  color: #606266;
}

.chart-day {
  font-size: 12px;
  color: #909399;
}

.danger {
  color: #f56c6c;
  font-weight: 600;
}
</style>
