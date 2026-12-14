<template>
  <!-- 任务中心：卡片列表（全中文），状态筛选，进行中的任务置顶带进度条 -->
  <div>
    <div class="head">
      <div>
        <h2 class="zg-page-title">任务中心</h2>
        <p class="zg-page-sub" style="margin-bottom:0">备课、生成视频等耗时操作都在后台排队进行，这里实时查看进度</p>
      </div>
      <el-button :icon="Refresh" circle @click="load" />
    </div>

    <!-- 状态筛选（分段控件） -->
    <div class="filters">
      <button v-for="f in FILTERS" :key="f.k" class="fbtn" :class="{ on: tab === f.k }" @click="tab = f.k">
        {{ f.name }}
        <span class="fc">{{ countOf(f.k) }}</span>
      </button>
    </div>

    <div v-if="shown.length" class="tlist">
      <div v-for="row in shown" :key="row.id" class="tcard" :class="row.status">
        <span class="ico" :style="{ background: metaOf(row).soft, color: metaOf(row).main }">
          <el-icon><component :is="metaOf(row).icon" /></el-icon>
        </span>
        <div class="body">
          <div class="l1">
            <b>{{ row.type_name }}</b>
            <el-tag size="small" round :type="metaOf(row).tag" effect="light">{{ metaOf(row).name }}</el-tag>
            <span class="time">{{ row.created_at }}</span>
          </div>
          <div class="l2">
            <span v-if="row.target" class="obj"><ZgIcon name="pin" /> {{ row.target }}</span>
            <span v-else class="obj dim">—</span>
            <span v-if="row.sub_total" class="sub">页面 {{ row.sub_done }}/{{ row.sub_total }}</span>
            <span v-if="!row.mine && row.owner" class="owner">由 {{ row.owner }} 发起</span>
          </div>
          <div v-if="row.status === 'running' || row.status === 'queued'" class="prog">
            <el-progress :percentage="row.progress" :stroke-width="8" :show-text="false"
                         :color="metaOf(row).main" striped striped-flow />
            <span class="pct">{{ row.progress }}%</span>
          </div>
          <div v-else-if="row.stage" class="stage">{{ row.stage }}</div>
          <el-tooltip v-if="row.error_msg" :content="row.error_msg" placement="top">
            <div class="err"><ZgIcon name="warn" /> {{ clip(row.error_msg, 60) }}</div>
          </el-tooltip>
        </div>
        <div class="ops">
          <el-button v-if="row.mine && ['queued', 'running'].includes(row.status)" size="small" text type="danger" @click="cancel(row.id)">取消</el-button>
          <el-button v-if="row.status === 'done' && openable(row)" size="small" text type="primary" @click="open(row)">查看结果 →</el-button>
        </div>
      </div>
    </div>
    <el-empty v-else :description="tab === 'all' ? '暂无任务，去备课或生成视频吧' : '这个状态下没有任务'" :image-size="80" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from'vue-router'
import { ElMessage } from'element-plus'
import { Refresh } from'@element-plus/icons-vue'
import { taskApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'

const router = useRouter()
const rows = ref([]); const tab = ref('all'); let tmr = null

const FILTERS = [
  { k:'all', name:'全部' }, { k:'running', name:'进行中' },
  { k:'queued', name:'排队中' }, { k:'done', name:'已完成' },
  { k:'failed', name:'失败' }
]

const META = {
  queued:  { name:'排队中', tag:'info',    icon:'Clock',        main:'#64748b', soft:'#f1f5f9' },
  running: { name:'进行中', tag:'primary', icon:'Loading',      main:'#4f46e5', soft:'#eef0ff' },
  done:    { name:'已完成', tag:'success', icon:'CircleCheck',  main:'#0d9488', soft:'#e6faf7' },
  failed:  { name:'失败',   tag:'danger',  icon:'CircleClose',  main:'#dc2626', soft:'#fdeaea' },
  cancelled: { name:'已取消', tag:'warning', icon:'Remove',     main:'#d97706', soft:'#fdf4e7' }
}
const metaOf = r => META[r.status] || META.queued
const countOf = k => k ==='all' ? rows.value.length : rows.value.filter(r => r.status === k).length

const shown = computed(() => {
  const list = tab.value ==='all' ? rows.value : rows.value.filter(r => r.status === tab.value)
  // 进行中 > 排队 > 其余按时间
  const order = { running: 0, queued: 1 }
  return [...list].sort((a, b) => (order[a.status] ?? 2) - (order[b.status] ?? 2) || b.id - a.id)
})

/* 结果可跳转的任务：本人任务全部可跳；他人任务仅讲解视频可跳（学生可看老师发布的视频） */
function openable(r) {
  if (r.mine) return ['ppt_generate','lecture_generate','structure','quiz_generate'].includes(r.task_type)
  return r.task_type ==='lecture_generate'
}
function open(r) {
  const res = r.result || {}
  if (r.task_type ==='lecture_generate' && r.ref_id) router.push(`/student/learn/${r.ref_id}`)
  else if (r.task_type ==='ppt_generate' && res.ppt_id) router.push(`/teacher/ppt/${res.ppt_id}`)
  else if (r.task_type ==='structure' && res.outline_id) router.push(`/teacher/video-parse`)
  else if (r.task_type ==='quiz_generate' && res.quiz_id) router.push(`/teacher/quiz/${res.quiz_id}`)
}

async function load() {
  rows.value = await taskApi.list()
}
onMounted(() => { load(); tmr = setInterval(load, 3000) })
onBeforeUnmount(() => clearInterval(tmr))
async function cancel(id) { await taskApi.cancel(id); ElMessage.info('已请求取消'); load() }
const clip = (x, n) => (x ||'').length > n ? x.slice(0, n) +'…' : x
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px; }
.filters { display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }
.fbtn { border: 1px solid var(--zg-border); background: #fff; border-radius: 999px;
  padding: 7px 18px; font-size: 14.5px; font-weight: 600; color: #475569; cursor: pointer;
  display: flex; align-items: center; gap: 7px; transition: .15s; }
.fbtn:hover { border-color: var(--zg-primary-2); }
.fbtn.on { background: var(--zg-primary); border-color: var(--zg-primary); color: #fff; }
.fc { font-size: 12px; background: rgba(0,0,0,.08); padding: 0 7px; border-radius: 999px; }
.fbtn.on .fc { background: rgba(255,255,255,.25); }

.tlist { display: flex; flex-direction: column; gap: 12px; }
.tcard { display: flex; align-items: flex-start; gap: 14px; background: var(--zg-card);
  border: 1px solid var(--zg-border); border-radius: 14px; padding: 16px 18px; box-shadow: var(--zg-shadow); }
.ico { width: 42px; height: 42px; border-radius: 12px; flex-shrink: 0; font-size: 21px;
  display: flex; align-items: center; justify-content: center; }
.body { flex: 1; min-width: 0; }
.l1 { display: flex; align-items: center; gap: 10px; }
.l1 b { font-size: 16px; color: var(--zg-text); }
.time { margin-left: auto; font-size: 12.5px; color: #b6c0d0; font-family: monospace; }
.l2 { margin-top: 5px; font-size: 14px; color: var(--zg-text-sub); display: flex; gap: 14px; }
.obj.dim { color: #cbd5e1; }
.owner { color: #94a3b8; font-size: 13px; margin-left: auto; }
.sub { color: var(--zg-primary); font-weight: 600; }
.prog { display: flex; align-items: center; gap: 12px; margin-top: 9px; }
.prog :deep(.el-progress) { flex: 1; }
.pct { font-size: 13.5px; font-weight: 700; color: var(--zg-primary); min-width: 38px; }
.stage { margin-top: 7px; font-size: 13.5px; color: var(--zg-text-sub); }
.err { margin-top: 6px; font-size: 13px; color: #dc2626; cursor: help; }
.ops { display: flex; flex-direction: column; gap: 4px; align-items: flex-end; flex-shrink: 0; }
</style>
