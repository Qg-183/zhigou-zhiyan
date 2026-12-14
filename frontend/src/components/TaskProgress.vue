<template>
  <!-- 异步生成任务通用进度组件：优先 SSE 实时推送，异常自动降级 1.5s 轮询 -->
  <div class="tp" v-if="task">
    <div class="row">
      <el-progress :percentage="task.progress" :status="elStatus"
                   :stroke-width="14" striped :striped-flow="running" style="flex:1" />
      <el-button v-if="running" size="small" type="danger" plain @click="cancel">取消任务</el-button>
    </div>
    <div class="stage">
      <el-tag size="small" :type="tagType">{{ statusText }}</el-tag>
      <span>{{ task.stage }}</span>
      <el-tag v-if="transport === 'poll'" size="small" type="info" effect="plain">
        轮询兜底
      </el-tag>
      <el-tag v-else-if="transport === 'sse'" size="small" type="success" effect="plain">
        实时同步
      </el-tag>
      <slot name="extra" :task="task" />
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { taskApi } from '@/api'
import { ElMessage } from 'element-plus'

const props = defineProps({ taskId: { type: Number, default: 0 } })
const emit = defineEmits(['done', 'failed'])
const task = ref(null)
const transport = ref('')          // sse | poll
let timer = null                   // 轮询定时器
let es = null                      // EventSource
let idleTimer = null               // SSE 静默超时（无消息 → 降级）

const running = computed(() => ['queued', 'running'].includes(task.value?.status))
const STATUS_TEXT = { queued: '排队中', running: '进行中', done: '已完成', failed: '失败', cancelled: '已取消' }
const statusText = computed(() => STATUS_TEXT[task.value?.status] || task.value?.status || '')
const elStatus = computed(() =>
  task.value?.status === 'done' ? 'success'
    : task.value?.status === 'failed' ? 'exception'
      : task.value?.status === 'cancelled' ? 'warning' : '')
const tagType = computed(() =>
  ({ done: 'success', failed: 'danger', cancelled: 'warning', running: 'primary' }[task.value?.status] || 'info'))

function terminal() {
  return ['done', 'failed', 'cancelled'].includes(task.value?.status)
}

function finish() {
  stopAll()
  if (task.value?.status === 'done') emit('done', task.value.result)
  if (task.value?.status === 'failed') emit('failed', task.value.error_msg)
}

function apply(t) {
  if (!t) return
  task.value = t
  if (terminal()) finish()
}

/* ---------- SSE ---------- */
function stopSse() {
  if (es) { es.close(); es = null }
  if (idleTimer) { clearTimeout(idleTimer); idleTimer = null }
}
function armIdle() {
  if (idleTimer) clearTimeout(idleTimer)
  idleTimer = setTimeout(() => {
    // 8 秒没收到任何快照：视为 SSE 不可用（代理缓冲/连接被掐），降级轮询
    if (!terminal()) { stopSse(); startPoll() }
  }, 8000)
}
function startSse() {
  const token = localStorage.getItem('zg_token') || ''
  if (!token || typeof EventSource === 'undefined') { startPoll(); return }
  try {
    es = new EventSource(`/api/tasks/${props.taskId}/stream?token=${encodeURIComponent(token)}`)
    transport.value = 'sse'
    armIdle()
    es.onmessage = e => {
      try {
        apply(JSON.parse(e.data))
        armIdle()
      } catch { /* 忽略非 JSON 注释帧 */ }
    }
    es.onerror = () => {
      stopSse()
      if (!terminal()) startPoll()   // 浏览器会重连，但这里显式降级更稳
    }
  } catch {
    startPoll()
  }
}

/* ---------- 轮询兜底 ---------- */
async function poll() {
  if (!props.taskId) return
  try {
    const t = await taskApi.get(props.taskId)
    apply(t)
  } catch { stopAll() }
}
function startPoll() {
  if (timer) return
  if (transport.value !== 'poll') transport.value = 'poll'
  poll()
  timer = setInterval(poll, 1500)
}

function stopAll() {
  stopSse()
  if (timer) { clearInterval(timer); timer = null }
}

function start() {
  if (!props.taskId) return
  stopAll()
  task.value = null
  transport.value = ''
  startSse()
}

async function cancel() {
  await taskApi.cancel(props.taskId)
  ElMessage.info('已请求取消')
}

onMounted(start)
onBeforeUnmount(stopAll)
watch(() => props.taskId, start)
</script>

<style scoped>
.tp { margin: 10px 0; }
.row { display: flex; align-items: center; gap: 12px; }
.stage { margin-top: 6px; font-size: 14px; color: var(--zg-text-sub); display: flex; align-items: center; gap: 8px; }
</style>
