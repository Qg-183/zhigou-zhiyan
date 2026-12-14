<template>
  <!-- 批量微课页（Juno）：勾选知识点 → 成本预估 → 扇出微课 → 进度墙 -->
  <div class="zg-fill-page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">批量微课生成</h2>
        <p class="zg-page-sub">按知识点批量生成 5 分钟微课 · 自动复用该知识点课件页 + Manim 动态板书 + TTS 音频缓存</p>
      </div>
      <div class="head-actions">
        <el-select v-model="subject" size="small" style="width:150px" @change="onSubject">
          <el-option v-for="c in courses" :key="c.id" :label="c.name" :value="c.name" />
        </el-select>
        <el-button size="small" @click="loadGraph"><ZgIcon name="refresh" /> 刷新知识点</el-button>
      </div>
    </div>

    <WorkflowStepper current="lecture" />

    <el-row class="zg-fill-panels" :gutter="16">
      <el-col :span="11">
        <div class="zg-card">
          <b><b class="stepno">1</b> 选择知识点（{{ picked.length }}）</b>
          <el-input v-model="kw" size="small" placeholder="搜索知识点…" clearable style="margin:10px 0" />
          <div class="picklist">
            <div v-for="n in filtered" :key="n.id" class="pk" :class="{ on: picked.includes(n.id) }"
                 @click="toggle(n.id)">
              <span class="nm">{{ n.name }}</span>
              <div class="pkright">
                <el-tag size="small" :type="n.pages ? 'success' : 'info'">{{ n.pages ? n.pages + '页素材' : '无课件页' }}</el-tag>
                <el-button v-if="!n.pages" size="small" type="warning" plain
                           @click.stop="toGenPpt(n)">去生成PPT</el-button>
              </div>
            </div>
          </div>
          <b style="display:block;margin:14px 0 8px"><b class="stepno">2</b> 成本预估</b>
          <div v-if="est" class="est">
            可生成 <b>{{ est.will_generate }}</b> 节微课 · 预计 <b>{{ est.est_minutes }}</b> 分钟成片 · 渲染约 <b>{{ fmtSec(est.est_render_seconds) }}</b>
            <p class="note">{{ est.note }}</p>
          </div>
          <el-button v-else size="small" :disabled="!picked.length" @click="estimate">计算预估 →</el-button>
          <el-button v-if="est" type="primary" style="width:100%;margin-top:12px" :loading="busy" @click="dispatch">
            <ZgIcon name="rocket" /> 派发 {{ est.will_generate }} 节微课
          </el-button>
        </div>
      </el-col>

      <el-col :span="13">
        <div class="zg-card">
          <div class="h2row">
            <b><b class="stepno">3</b> 生成进度</b>
            <el-button v-if="rows.length" size="small" text @click="loadProgress">刷新</el-button>
          </div>
          <el-empty v-if="!rows.length" description="尚未派发生成任务" :image-size="60">
            <el-button size="small" type="primary" @click="startGuide">
              {{ picked.length ? '计算预估并派发' : '去左侧勾选知识点' }}
            </el-button>
          </el-empty>
          <div v-for="r in rows" :key="r.task_id" class="mrow">
            <span class="mtag"><ZgIcon name="film" /> {{ r.tag }}</span>
            <el-progress :percentage="r.progress" :status="stStatus(r.status)" style="flex:1" />
            <span class="st" :class="r.status">{{ stName(r.status) }}</span>
            <el-button v-if="r.lecture_id" size="small" text type="primary"
                       @click="$router.push(`/student/learn/${r.lecture_id}`)">预览 →</el-button>
          </div>
          <p v-if="running" class="hint">生成在后台队列进行，本页会自动刷新（每6秒）。多节微课串行渲染，请耐心等待。</p>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from'element-plus'
import { lunaApi, junoApi, courseApi } from'@/api'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import ZgIcon from '@/components/ZgIcon.vue'

const router = useRouter()
const subject = ref('计算机')
const courses = ref([])

const nodes = ref([]), picked = ref([]), kw = ref('')
const est = ref(null), rows = ref([]), busy = ref(false)
const running = computed(() => rows.value.some(r => ['queued','running'].includes(r.status)))

let tmr = null
onMounted(async () => {
  courses.value = await courseApi.list()
  if (courses.value.length && !courses.value.some(c => c.name === subject.value))
    subject.value = courses.value[0].name
  await loadGraph()
  await loadProgress()
  tmr = setInterval(async () => {
    if (running.value) await loadProgress()
  }, 6000)
})
onBeforeUnmount(() => clearInterval(tmr))

function onSubject() {
  picked.value = []
  est.value = null
  loadGraph()
}

async function loadGraph() {
  const d = await lunaApi.graph(subject.value)
  nodes.value = d.nodes
}
const filtered = computed(() =>
  nodes.value.filter(n => !kw.value || n.name.includes(kw.value)))
function toggle(id) {
  const i = picked.value.indexOf(id)
  i >= 0 ? picked.value.splice(i, 1) : picked.value.push(id)
  est.value = null
}
function toGenPpt(n) {
  router.push({ path: '/teacher/ppt-generate', query: { tag_id: n.id, name: n.name, subject: subject.value } })
}
function fmtSec(s) {
  return s >= 60 ? `${Math.round(s / 60)} 分钟` : `${s} 秒`
}
async function estimate() {
  est.value = await junoApi.microEstimate(picked.value)
  if (!est.value.will_generate) ElMessage.warning('所选知识点都还没有可用课件页，请先生成课件')
}
/* 空状态一键引导：未选知识点→定位左侧列表；已选→预估/派发 */
function startGuide() {
  if (!picked.value.length) {
    document.querySelector('.picklist')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    ElMessage.info('先在左侧勾选要生成微课的知识点')
    return
  }
  est.value ? dispatch() : estimate()
}
async function dispatch() {
  const ok = est.value.items.filter(i => i.ok).map(i => i.tag_id)
  busy.value = true
  try {
    await junoApi.microBatch(ok)
    ElMessage.success(`已派发 ${ok.length} 节微课，进入生成队列`)
    await loadProgress()
  } finally { busy.value = false }
}
async function loadProgress() {
  // 用户端不呈现失败行：失败任务后台自动重试中（stage=自动重试中 视作排队），
  // 重试耗尽仍失败的由后端直接不返回（micro_progress 过滤）
  rows.value = (await junoApi.microProgress()).slice(0, 24)
}
const stName = s => ({ queued:'排队', running:'生成中', done:'完成', failed:'失败', cancelled:'已取消' }[s] || s)
const stStatus = s => ({ done:'success', failed:'exception', cancelled:'warning' }[s])
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.head-actions { display: flex; gap: 8px; align-items: center; }
.picklist { max-height: 300px; overflow: auto; display: flex; flex-direction: column; gap: 6px; }
.pk { display: flex; justify-content: space-between; align-items: center; padding: 7px 12px; border-radius: 8px;
      background: #f5f8ff; cursor: pointer; border: 1px solid var(--zg-border); font-size: 14px; }
.pk:hover { border-color: var(--zg-primary-2); }
.pk.on { background: var(--zg-primary-soft); border-color: var(--zg-primary); }
.pk .nm { color: #1e293b; font-weight: 500; }
.pkright { display: flex; align-items: center; gap: 8px; }
.est { background: var(--zg-primary-soft); border-radius: 10px; padding: 12px 14px; font-size: 14.5px; color: #33415c; }
.est b { color: var(--zg-primary); font-size: 17px; }
.est .note { font-size: 12.5px; color: #64748b; margin: 6px 0 0; }
.h2row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.mrow { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px dashed var(--zg-border); }
.mtag { font-size: 14px; color: #1e293b; min-width: 120px; }
.st { font-size: 13px; min-width: 56px; text-align: center; color: #64748b; }
.st.done { color: #15803d; }
.st.failed { color: #ef4444; }
.hint { font-size: 13px; color: #94a3b8; margin-top: 10px; }
</style>
