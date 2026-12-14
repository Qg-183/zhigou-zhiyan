<template>
  <!-- 页面4 授课视频解析页（流程B）：分片上传+断点续传 → Whisper字幕 → 结构化大纲树编辑 -->
  <div class="zg-fill-page">
  <WorkflowStepper current="prepare" />
  <el-row class="zg-fill-panels" :gutter="16">
    <el-col :span="10">
      <div class="zg-card">
        <div class="course-row">
          <b>所属课程</b>
          <el-select v-model="subject" size="small" style="width:180px" placeholder="请选择课程">
            <el-option v-for="c in courses" :key="c.id" :label="c.name" :value="c.name" />
          </el-select>
        </div>
        <b>① 上传讲师授课视频（mp4，支持断点续传）</b>
        <el-upload drag :auto-upload="false" :on-change="onFile" accept="video/mp4,video/*" :show-file-list="false" style="margin-top:10px">
          <el-icon size="42"><UploadFilled /></el-icon>
          <div>拖拽视频到这里 / 点击选择文件</div>
          <template #tip><div style="font-size: 14px;color:#94a3b8">分片5MB上传，时长不超过 1 小时、文件不超过 5GB，中断后重选同一文件自动续传</div></template>
        </el-upload>
        <el-progress v-if="upPercent > 0 && upPercent < 100" :percentage="upPercent" style="margin-top:10px" />
        <div v-if="assetId" class="done"><ZgIcon name="checkc" /> 上传完成（时长 {{ duration.toFixed(0) }}s），asset #{{ assetId }}</div>

        <div style="margin-top:12px; display:flex; gap:10px">
          <el-button type="primary" :disabled="!assetId" :loading="busyT" @click="transcribe">② 语音转文字（千问ASR，失败自动回退本地Whisper）</el-button>
          <el-button type="success" :disabled="!hasTr" :loading="busyS" @click="structure">③ 生成知识框架+详细内容</el-button>
        </div>
        <TaskProgress v-if="task1" :task-id="task1" @done="onTransDone" />
        <TaskProgress v-if="task2" :task-id="task2" @done="onStructDone" />
      </div>

      <div v-if="assetId" class="zg-card">
        <b>原视频预览（支持倍速与拖动）</b>
        <VideoPlayer v-if="videoUrl" ref="vpEl" :src="videoUrl" style="margin-top:8px" />
      </div>

      <div v-if="segments.length" class="zg-card">
        <b>转写字幕面板（点击定位视频）</b>
        <el-tag size="small" style="margin-left:6px">平均置信度 {{ (avgConf * 100).toFixed(0) }}%</el-tag>
        <div class="subs">
          <div v-for="(s, i) in segments" :key="i" class="sub" @click="seek(s.start)">
            <span class="t">{{ fmt(s.start) }}</span> {{ s.text }}
          </div>
        </div>
      </div>
    </el-col>

    <el-col :span="14">
      <div class="zg-card">
        <div class="head">
          <b>④ 知识导图（Kimi框架 · DeepSeek详细知识点 · 点击节点回跳原视频）</b>
          <div v-if="outlineId">
            <el-button size="small" @click="enrich"><ZgIcon name="search" /> 检索配套资料</el-button>
            <el-button size="small" @click="openExport(`/api/exports/outline/${outlineId}`)">导出大纲 MD</el-button>
            <el-button size="small" type="warning" :disabled="filling" @click="genPpt">⑤ 生成 PPT →</el-button>
          </div>
        </div>
        <div v-if="typeStats" class="legend">
          <el-tag v-for="(n, k) in typeStats" :key="k" size="small" :color="COLORS[k]" effect="dark" style="border:none;color:#fff;margin-right:6px">{{ TYPES[k] }} × {{ n }}</el-tag>
        </div>
        <OutlineTree v-if="tree.length" :tree="tree" :filling="filling" :title="videoTitle"
                     @save="saveTree" @seek-video="n => seek(n.time_start)" />
        <el-empty v-else description="上传视频 → 转写 → 生成框架后在此查看知识导图" :image-size="70">
          <el-button size="small" @click="transcribe" :disabled="!assetId">先做语音转写</el-button>
          <el-button size="small" type="primary" @click="structure" :disabled="!hasTr">生成知识框架</el-button>
        </el-empty>
      </div>
    </el-col>
  </el-row>
  </div>
</template>

<script setup>
import { ref, nextTick, onMounted } from 'vue'
import { useRouter } from'vue-router'
import { ElMessage } from'element-plus'
import OutlineTree from'@/components/OutlineTree.vue'
import TaskProgress from'@/components/TaskProgress.vue'
import VideoPlayer from'@/components/VideoPlayer.vue'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import { assetApi, outlineApi, chunkUploadVideo, courseApi } from'@/api'
import { openExport } from '@/utils/export'
import ZgIcon from '@/components/ZgIcon.vue'
import { saveCtx } from '@/utils/workflow'

const router = useRouter()
const TYPES = { intro:'导入案例', definition:'核心定义', principle:'原理', example:'例题', pitfall:'易错点', summary:'总结', section:'章节' }
const COLORS = { intro:'#22c55e', definition:'#3b82f6', principle:'#8b5cf6', example:'#f59e0b', pitfall:'#ef4444', summary:'#06b6d4', section:'#64748b' }

const assetId = ref(0); const duration = ref(0); const videoUrl = ref('')
const courses = ref([]); const subject = ref('')
const upPercent = ref(0)
const busyT = ref(false); const busyS = ref(false)
const task1 = ref(0); const task2 = ref(0)
const segments = ref([]); const avgConf = ref(0); const hasTr = ref(false)
const outlineId = ref(0); const tree = ref([]); const typeStats = ref(null)
const filling = ref(false); const videoTitle = ref('知识框架')
const vpEl = ref(null)

onMounted(async () => {
  courses.value = await courseApi.list()
  subject.value = courses.value[0]?.name || ''
})

async function onFile(file) {
  upPercent.value = 1
  try {
    const id = await chunkUploadVideo(file.raw, p => { upPercent.value = p })
    assetId.value = id
    const tr = await assetApi.transcript(id)
    videoUrl.value = tr?.video_url ||''
    ElMessage.success('视频上传完成')
  } catch (e) {
    upPercent.value = 0
    const msg = e?.message || '视频上传失败'
    // 时长超限等本地校验直接提示；接口错误由 axios 拦截器提示
    if (msg.includes('1 小时') || msg.includes('时长') || msg.includes('上限')) ElMessage.error(msg)
  }
}
function seek(t) { vpEl.value?.seek(t) }
const fmt = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2,'0')}`

async function transcribe() {
  busyT.value = true
  try { const d = await assetApi.transcribe(assetId.value); task1.value = d.task_id }
  finally { busyT.value = false }
}
async function onTransDone() {
  const d = await assetApi.transcript(assetId.value)
  segments.value = d.segments; avgConf.value = d.avg_confidence; hasTr.value = true
  videoUrl.value = d.video_url; duration.value = d.duration
  ElMessage.success('字幕转写完成')
}

async function structure() {
  if (!subject.value) return ElMessage.warning('请先选择课程')
  busyS.value = true
  try {
    const d = await assetApi.structure(assetId.value, { subject: subject.value })
    outlineId.value = d.outline_id; task2.value = d.task_id
    saveCtx({ subject: subject.value, outline: d.outline_id })
    pollStructure(d.task_id, d.outline_id)
  } finally { busyS.value = false }
}
async function pollStructure(tid, oid) {
  // 两段式异步任务：Kimi框架落库(进度≥32)即先渲染导图骨架，
  // DeepSeek内容填充期间 filling=true，任务完成后再刷新一次拿全文
  const { taskApi } = await import('@/api')
  let shown = false
  for (let i = 0; i < 150; i++) {
    const t = await taskApi.get(tid)
    if (t.status ==='failed') return ElMessage.error('知识框架生成失败：' + t.error_msg)
    if (!shown && t.progress >= 32) {
      try {
        const tr = await outlineApi.tree(oid)
        if (tr.tree.length) {
          tree.value = tr.tree; shown = true; filling.value = t.status !=='done'
          videoTitle.value = tr.outline?.title ||'知识框架'
        }
      } catch { /* 框架未落库，下轮再试 */ }
    }
    if (t.status ==='done') break
    await new Promise(r => setTimeout(r, 2000))
  }
  filling.value = false
}
async function onStructDone(r) {
  await loadTree(); ElMessage.success(`知识框架+详细内容生成完成（${r.node_count}个节点）`)
}
async function loadTree() {
  const tr = await outlineApi.tree(outlineId.value)
  tree.value = tr.tree
  videoTitle.value = tr.outline?.title ||'知识框架'
  const o = (await outlineApi.list()).find(x => x.id === outlineId.value)
  typeStats.value = o?.type_stats
}

async function enrich() { await outlineApi.enrich(outlineId.value); await loadTree(); ElMessage.success('已检索向量库配套资料富化节点') }
async function saveTree(nodes) {
  await outlineApi.saveTree(outlineId.value, nodes); await loadTree()
  ElMessage.success('大纲已保存')
}
async function genPpt() {
  if (!subject.value) return ElMessage.warning('请先选择课程')
  await outlineApi.confirm(outlineId.value)
  saveCtx({ subject: subject.value, outline: outlineId.value })
  const d = await outlineApi.genPptFromOutline(outlineId.value, { page_hint: 12, subject: subject.value })
  router.push({ path:'/teacher/lecture', query: { task: d.task_id, outline: outlineId.value } })
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.course-row { display: flex; align-items: center; gap: 10px; margin-bottom: 10px;
  padding-bottom: 10px; border-bottom: 1px dashed var(--zg-border); }
.done { margin-top: 8px; font-size: 13px; color: #14603f; }
.subs { max-height: 300px; overflow-y: auto; margin-top: 8px; }
.sub { font-size: 13px; padding: 5px 8px; border-radius: 6px; cursor: pointer; color: #33415c; }
.sub:hover { background: #eef2fa; }
.sub .t { color: var(--zg-primary-light); font-family: monospace; margin-right: 6px; }
.legend { margin-bottom: 8px; }
</style>
