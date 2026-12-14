<template>
  <!-- 顶栏「后台任务中心」：教师/学生离开生产页后仍能看到渲染、批量微课、OCR 等异步任务；
       完成/失败时站内 + 桌面通知，点击直达产物 -->
  <el-popover v-model:visible="open" placement="bottom-end" :width="372" trigger="click"
              popper-class="zg-task-pop" @show="load">
    <template #reference>
      <button class="tt-btn" :class="{ busy: running.length }" :title="`后台任务（${running.length} 个进行中）`">
        <el-icon :size="18"><Bell /></el-icon>
        <span v-if="running.length" class="tt-dot">{{ running.length > 9 ? '9+' : running.length }}</span>
      </button>
    </template>

    <div class="tt">
      <div class="tt-head">
        <b>后台任务</b>
        <span class="tt-sub">{{ running.length ? `${running.length} 个进行中` : '暂无进行中任务' }}</span>
        <el-button text size="small" @click="load">刷新</el-button>
      </div>

      <el-scrollbar max-height="372px">
        <el-empty v-if="!mine.length" :image-size="52"
                  description="任务在后台继续执行，离开页面也不会中断" />
        <div v-for="t in mine" :key="t.id" class="ti" :class="t.status">
          <div class="ti-top">
            <span class="ti-name">{{ t.type_name }}</span>
            <el-tag size="small" :type="tagType(t.status)">{{ statusText(t.status) }}</el-tag>
          </div>
          <div class="ti-target" :title="t.target">{{ t.target || '—' }}</div>
          <el-progress v-if="isRunning(t)" :percentage="t.progress" :stroke-width="7" striped striped-flow />
          <div class="ti-foot">
            <span class="ti-stage" :class="{ err: t.status === 'failed' }">
              {{ t.status === 'failed' ? (t.error_msg || '执行失败') : t.stage }}
            </span>
            <el-button v-if="isRunning(t)" text size="small" type="danger" @click="cancel(t)">取消</el-button>
            <el-button v-else-if="t.status === 'done'" text size="small" type="primary" @click="jump(t)">查看产物 →</el-button>
            <el-button v-else text size="small" @click="jump(t)">查看 →</el-button>
          </div>
        </div>
      </el-scrollbar>

      <div class="tt-foot">
        <template v-if="!desktopOn">
          <span>开启桌面通知，任务完成第一时间提醒</span>
          <el-button text size="small" type="primary" @click="askNotify">开启</el-button>
        </template>
        <span v-else class="tt-ok">桌面通知已开启</span>
      </div>
    </div>
  </el-popover>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { ElNotification } from 'element-plus'
import { taskApi } from '@/api'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const store = useUserStore()
const open = ref(false)
const mine = ref([])
const desktopOn = ref(typeof Notification !== 'undefined' && Notification.permission === 'granted')

const prevStatus = {}
let ready = false
let timer = null

const running = computed(() => mine.value.filter(isRunning))
const isRunning = t => ['queued', 'running'].includes(t?.status)
const statusText = s => ({ queued: '排队中', running: '进行中', done: '已完成',
                           failed: '失败', cancelled: '已取消' }[s] || s)
const tagType = s => ({ queued: 'info', running: 'primary', done: 'success',
                        failed: 'danger', cancelled: 'warning' }[s] || 'info')

/* 本人任务列表（/api/tasks?scope=mine，接口契约不变） */
async function load() {
  try {
    const list = await taskApi.list('mine')
    const changed = []
    list.forEach(t => {
      const old = prevStatus[t.id]
      if (ready && old && ['queued', 'running'].includes(old) && ['done', 'failed'].includes(t.status)) changed.push(t)
      prevStatus[t.id] = t.status
    })
    mine.value = list
    ready = true
    changed.forEach(notify)
  } catch { /* 拦截器已提示 */ }
}

function notify(t) {
  const okDone = t.status === 'done'
  const title = `${okDone ? '后台任务完成' : '后台任务失败'}：${t.type_name}`
  const body = okDone ? (t.target || '点击查看产物') : (t.error_msg || '点击查看详情')
  ElNotification({
    title, message: body, type: okDone ? 'success' : 'error', duration: 8000,
    onClick: () => { jump(t) }
  })
  try {
    if (desktopOn.value) {
      const n = new Notification(title, { body, tag: `zg-task-${t.id}` })
      n.onclick = () => { window.focus(); jump(t) }
    }
  } catch { /* 浏览器不支持则只留站内通知 */ }
}

async function askNotify() {
  if (typeof Notification === 'undefined') return
  const p = await Notification.requestPermission()
  desktopOn.value = p === 'granted'
}

/* 任务类型 → 产物详情页（保持既有路由与角色边界） */
function targetOf(t) {
  const r = t.result || {}
  const isStudent = store.role === 'student'
  const teacherPath = p => (isStudent ? '/student' : (store.role === 'admin' ? '/tasks' : p))
  switch (t.task_type) {
    case 'ppt_generate': return r.ppt_id ? teacherPath(`/teacher/ppt/${r.ppt_id}`) : teacherPath('/teacher/ppt-generate')
    case 'structure': return r.outline_id ? teacherPath(`/teacher/prepare?outline=${r.outline_id}`) : teacherPath('/teacher/prepare')
    case 'transcribe': return teacherPath('/teacher/video-parse')
    case 'lecture_generate':
    case 'lecture_regen_page': return r.lesson_video_id ? `/student/learn/${r.lesson_video_id}` : teacherPath('/teacher/lecture')
    case 'quiz_generate': return r.quiz_id ? teacherPath(`/teacher/quiz/${r.quiz_id}`) : teacherPath('/teacher/quiz')
    case 'work_generate': return '/student/works'
    case 'weakness_rebuild': return '/student/weakness'
    case 'ocr_finetune': return '/student/handwriting'
    case 'juno_batch_micro': return teacherPath('/teacher/micro')
    case 'ask_generate': return isStudent ? '/student/asks' : teacherPath('/teacher/asks')
    case 'verity_review': return teacherPath('/teacher/review')
    default: return store.role === 'admin' ? '/tasks' : (isStudent ? '/student' : '/teacher')
  }
}

function jump(t) {
  open.value = false
  router.push(targetOf(t))
}

async function cancel(t) {
  await taskApi.cancel(t.id)
  load()
}

onMounted(() => { load(); timer = setInterval(load, 8000) })
onBeforeUnmount(() => clearInterval(timer))
</script>

<style scoped>
.tt-btn {
  position: relative; width: 36px; height: 36px; border-radius: 10px; cursor: pointer;
  border: 1px solid var(--zg-border); background: #fff; color: var(--zg-text-sub);
  display: inline-flex; align-items: center; justify-content: center; transition: .15s;
}
.tt-btn:hover { color: var(--zg-primary); border-color: var(--zg-primary-2); background: var(--zg-primary-soft); }
.tt-btn.busy { color: var(--zg-primary); border-color: var(--zg-primary-2); }
.tt-dot {
  position: absolute; top: -6px; right: -6px; min-width: 17px; height: 17px; padding: 0 4px;
  border-radius: 9px; background: #f59e0b; color: #fff; font-size: 10.5px; font-weight: 800;
  display: flex; align-items: center; justify-content: center; border: 2px solid #fff;
}
.tt { font-size: 13.5px; }
.tt-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.tt-head b { font-size: 15px; color: var(--zg-text); }
.tt-sub { color: var(--zg-text-sub); font-size: 12.5px; flex: 1; }
.ti { padding: 9px 10px; border: 1px solid var(--zg-border); border-radius: 10px; margin-bottom: 8px; }
.ti.failed { border-color: #fecaca; background: #fff7f7; }
.ti-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.ti-name { font-weight: 600; color: var(--zg-text); }
.ti-target { margin: 4px 0 6px; font-size: 12.5px; color: var(--zg-text-sub);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ti-foot { display: flex; align-items: center; gap: 8px; margin-top: 6px; }
.ti-stage { font-size: 12.5px; color: var(--zg-text-sub); flex: 1; min-width: 0;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ti-stage.err { color: #dc2626; }
.tt-foot { display: flex; align-items: center; gap: 8px; padding-top: 8px; margin-top: 2px;
  border-top: 1px dashed var(--zg-border); font-size: 12.5px; color: var(--zg-text-sub); }
.tt-ok { color: #15803d; }
</style>
