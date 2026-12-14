<template>
  <!-- 视频生成中心：参数 → ①AI出讲稿 → 教师审核讲稿 → ②批准渲染 → 新窗口预览 -->
  <div class="zg-fill-page page">
    <WorkflowStepper current="lecture" />
    <el-row class="zg-fill-panels" :gutter="16">
      <el-col :span="10">
        <div class="zg-card">
          <b>① 选择 PPT 并配置生成参数</b>
          <el-form label-width="100px" style="margin-top:12px">
            <el-form-item label="课程">
              <el-select v-model="subject" style="width:100%" @change="onSubject">
                <el-option v-for="c in courses" :key="c.id" :label="c.name" :value="c.name" />
              </el-select>
            </el-form-item>
            <el-form-item label="PPT">
              <el-select v-model="pptId" filterable style="width:100%" @change="selPpt">
                <el-option v-for="p in filteredPpts" :key="p.id" :label="`${p.id}. ${p.title}（${p.pages}页）`" :value="p.id" />
              </el-select>
              <el-button size="small" type="warning" plain style="margin-top:6px"
                         @click="$router.push({ path: '/teacher/ppt-generate', query: { subject } })">没有合适PPT？去生成 →</el-button>
            </el-form-item>
            <el-form-item label="讲解风格">
              <el-radio-group v-model="cfg.style">
                <el-radio-button value="plain">通俗讲解</el-radio-button>
                <el-radio-button value="story">趣味故事</el-radio-button>
                <el-radio-button value="review">复习提纲</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="音色">
              <el-select v-model="cfg.voice" style="width:100%">
                <el-option v-for="v in voices" :key="v.id" :label="v.name" :value="v.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="语速">
              <el-slider v-model="speedPct" :min="-50" :max="80" :step="10" show-stops
                         :format-tooltip="v => `${v > 0 ? '+' : ''}${v}%`" />
              <span style="font-size: 14px;color:#94a3b8">语速/音色变化会使全部页片段缓存失效（声音也是片段内容）</span>
            </el-form-item>
            <el-form-item label="时长上限">
              <el-input-number v-model="cfg.target_minutes" :min="0" :max="60" />
              <span style="font-size: 14px;color:#94a3b8;margin-left:8px">0=按内容自适应</span>
            </el-form-item>
            <el-form-item label="板书动画">
              <el-switch v-model="cfg.include_board" />
              <span style="font-size: 14px;color:#94a3b8;margin-left:8px">Manim公式板书（本地渲染，失败自动降级）</span>
            </el-form-item>
          </el-form>

          <SegmentReusePanel ref="reusePanel" :ppt-id="pptId" />

          <!-- 阶段化主按钮：未出稿→生成讲稿；待审→审核面板；已批→渲染中/完成 -->
          <el-button v-if="phase === 'idle'" type="primary" size="large" style="width:100%;margin-top:12px"
                     :disabled="!pptId" :loading="busy" @click="start">
            <ZgIcon name="write" /> 第一步 · AI 生成讲解稿（不渲染视频）
          </el-button>
          <el-button v-else-if="phase === 'scripting'" size="large" style="width:100%;margin-top:12px" disabled>
            AI 改写讲稿中…
          </el-button>
          <template v-else-if="phase === 'review'">
            <el-alert type="warning" :closable="false" style="margin-top:12px"
                      title="讲稿已生成，请先在右侧审核。视频不会自动渲染——审核通过后才会开始生成。" />
            <el-button type="warning" size="large" style="width:100%;margin-top:10px"
                       :loading="busy" @click="approve"><ZgIcon name="checkc" /> 审核通过 · 开始生成讲解视频</el-button>
          </template>
          <TaskProgress v-if="taskId && phase !== 'review'" :task-id="taskId" @done="onPlanDone" @failed="onFail" style="margin-top:10px" />
          <PageGenProgress v-if="lvId && phase === 'rendering'" :lv-id="lvId" @retry="retryPage"
                           @done="onComposed" ref="pageProg" />

          <!-- 单页断点重试：只重跑该页，可顺带微调讲稿/音色/语速 -->
          <el-dialog v-model="retryDlg" :title="`第 ${retryTarget} 页 · 局部重合成`" width="560px"
                     :close-on-click-modal="false">
            <el-alert type="info" :closable="false" show-icon style="margin-bottom:12px"
                      title="只重新配音并渲染这一页，其余页面复用现有片段，不会整条视频重跑。" />
            <el-form label-width="86px">
              <el-form-item label="本页讲稿">
                <el-input v-model="retryForm.script_text" type="textarea" :rows="5"
                          placeholder="留空 = 沿用当前讲稿；修改后仅本页生效" />
              </el-form-item>
              <el-form-item label="音色">
                <el-select v-model="retryForm.voice" style="width:100%">
                  <el-option v-for="v in voices" :key="v.id" :label="v.name" :value="v.id" />
                </el-select>
              </el-form-item>
              <el-form-item label="语速">
                <el-slider v-model="retrySpeedPct" :min="-50" :max="80" :step="10" show-stops
                           :format-tooltip="v => `${v > 0 ? '+' : ''}${v}%`" />
              </el-form-item>
            </el-form>
            <TaskProgress v-if="regenTaskId" :task-id="regenTaskId"
                          @done="onRegenDone" @failed="onRegenFailed" />
            <template #footer>
              <el-button size="small" @click="retryDlg = false">取消</el-button>
              <el-button size="small" type="warning" :loading="retryBusy === retryTarget"
                         @click="doRetryPage">仅重合成此页</el-button>
            </template>
          </el-dialog>
        </div>
      </el-col>

      <el-col :span="14">
        <!-- 讲稿审核面板（待审/审核中显示；已成片后收起） -->
        <div v-if="lecture && phase !== 'done'" class="zg-card">
          <div class="head">
            <b><ZgIcon name="memo" /> 讲解稿审核（{{ lecture.pages?.length || 0 }} 页 · 逐页可改可试听）</b>
            <el-tag v-if="phase === 'review'" type="warning" size="small">待审核</el-tag>
            <el-tag v-else-if="phase === 'rendering'" type="success" size="small">已批准 · 渲染中</el-tag>
          </div>
          <p class="sub">AI 已把 PPT 要点改写成通俗口头讲稿（非朗读原文）。逐页确认或修改，全部满意后点左侧"审核通过"开始渲染。</p>
          <el-scrollbar max-height="480px">
            <el-collapse v-if="lecture.pages?.length">
              <el-collapse-item v-for="p in lecture.pages" :key="p.page_no"
                                :title="`第${p.page_no}页 · ${clip(p.title, 22)}`" :name="p.page_no">
                <el-input v-model="p.script_text" type="textarea" :rows="4"
                          :disabled="phase !== 'review'" @input="p._dirty = true" />
                <div style="margin-top:6px">
                  <el-button size="small" @click="audition(p)"><ZgIcon name="audio" /> 试听</el-button>
                  <el-button v-if="phase === 'review' && p._dirty" size="small" type="warning"
                             @click="saveScript(p)"><ZgIcon name="save" /> 保存该页</el-button>
                  <el-tag v-else-if="p._dirty && phase === 'review'" size="small" type="info">未保存</el-tag>
                  <audio v-if="p._audio" :src="p._audio" controls style="height:28px;margin-left:8px" />
                </div>
              </el-collapse-item>
            </el-collapse>
            <el-empty v-else description="讲稿生成中…" :image-size="60" />
          </el-scrollbar>
        </div>

        <!-- 完成态 -->
        <div v-if="phase === 'done'" class="zg-card">
          <div class="head">
            <b><ZgIcon name="checkc" /> 视频生成完成</b>
            <div>
              <el-button size="small" type="primary" @click="openPreview(lectureId)"><ZgIcon name="preview" /> 新窗口预览</el-button>
              <el-button size="small" @click="dl"><ZgIcon name="download" /> 下载视频</el-button>
              <el-button size="small" @click="openExport(`/api/exports/lecture/${lectureId}`)">导出讲稿 MD</el-button>
              <el-button size="small" @click="openExport(`/api/exports/lecture/${lectureId}?format=html`)">打印讲义 / PDF</el-button>
            </div>
          </div>
          <div class="meta" v-if="lvDone">
            <el-tag size="small">时长 {{ (lvDone.total_duration / 60).toFixed(1) }} 分钟</el-tag>
            <el-tag size="small" type="success">复用 {{ lvDone.reused_count }} 页</el-tag>
            <el-tag size="small" type="warning">新渲 {{ lvDone.rendered_count }} 页</el-tag>
            <el-tag size="small" type="info">节省 {{ (lvDone.saved_ms / 1000).toFixed(0) }}s 渲染</el-tag>
          </div>
          <PageRegenStrip :items="stripItems" :active-page="0" :busy-page="regenBusy"
                          @seek="() => {}" @regen="retryPage" />
        </div>

        <!-- 成功视频列表（只保留已完成） -->
        <div class="zg-card">
          <b>已生成讲解视频（成功 {{ filteredLectures.length }} 部）</b>
          <el-table :data="filteredLectures" size="small" style="margin-top:8px" max-height="300">
            <el-table-column prop="title" label="课件" show-overflow-tooltip />
            <el-table-column prop="duration" label="时长" width="80">
              <template #default="{ row }">{{ (row.duration / 60).toFixed(1) }}min</template>
            </el-table-column>
            <el-table-column prop="created_at" label="时间" width="120" />
            <el-table-column label="操作" width="260">
              <template #default="{ row }">
                <el-button size="small" text type="primary" @click="openPreview(row.id)"><ZgIcon name="preview" /> 预览</el-button>
                <el-button size="small" text type="warning" @click="rebuild(row)">增量重生成</el-button>
                <el-popconfirm title="删除该视频？音视频文件一并删除（课件保留）。" width="250"
                               @confirm="delLecture(row.id)">
                  <template #reference><el-button size="small" text type="danger">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="!filteredLectures.length" description="本课程还没有成功的讲解视频" :image-size="60" />
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from'vue-router'
import { ElMessage } from'element-plus'
import TaskProgress from'@/components/TaskProgress.vue'
import SegmentReusePanel from'@/components/SegmentReusePanel.vue'
import PageGenProgress from'@/components/PageGenProgress.vue'
import PageRegenStrip from'@/components/PageRegenStrip.vue'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import { pptApi, lectureApi, lessonApi, courseApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'
import { openSingleWindow, downloadUrl } from '@/utils/singleWindow'
import { openExport } from '@/utils/export'
import { saveCtx } from '@/utils/workflow'

const route = useRoute()
const ppts = ref([]); const pptId = ref(0); const busy = ref(false)
const courses = ref([]); const subject = ref('')
const taskId = ref(0); const lvId = ref(0); const lvDone = ref(null)
const lectureId = ref(0); const lecture = ref(null)
const lectures = ref([]); const regenBusy = ref(0)
const reusePanel = ref(); const pageProg = ref()
// 单页断点重试弹窗：仅重合成目标页，可局部微调讲稿/音色/语速
const retryDlg = ref(false), retryTarget = ref(0), regenTaskId = ref(0)
const retrySpeedPct = ref(0)
const retryForm = reactive({ script_text: '', voice: 'zh-CN-XiaoxiaoNeural' })
// idle=未出稿 scripting=出稿中 review=待审核 rendering=渲染中 done=已成片
const phase = ref('idle')
const cfg = reactive({ style:'plain', voice:'zh-CN-XiaoxiaoNeural', target_minutes: 0, include_board: true })
const speedPct = ref(0)
const speed = computed(() => `${speedPct.value > 0 ?'+' :''}${speedPct.value}%`)
const voices = [
  { id:'zh-CN-XiaoxiaoNeural', name:'晓晓 · 女声亲切' },
  { id:'zh-CN-YunxiNeural', name:'云希 · 男声阳光' },
  { id:'zh-CN-YunjianNeural', name:'云健 · 男声沉稳' },
  { id:'zh-CN-XiaoyiNeural', name:'晓伊 · 女声活泼' },
  { id:'zh-CN-YunyangNeural', name:'云扬 · 男声播音' }]
const clip = (s, n) => (s ||'').length > n ? s.slice(0, n) +'…' : (s ||'')
const filteredPpts = computed(() => ppts.value.filter(p => !subject.value || p.subject === subject.value))
const filteredLectures = computed(() => lectures.value.filter(l => !subject.value || !l.subject || l.subject === subject.value))

onMounted(async () => {
  courses.value = await courseApi.list()
  subject.value = String(route.query.subject || courses.value[0]?.name || '')
  ppts.value = (await pptApi.list()).filter(p => p.owner_role ==='teacher')
  if (route.query.ppt) {
    const p = ppts.value.find(x => x.id === +route.query.ppt)
    if (p?.subject) subject.value = p.subject
    pptId.value = +route.query.ppt; selPpt()
  }
  await loadLectures()
})
onBeforeUnmount(() => clearInterval(ptimer))

let curPpt = null
function onSubject() {
  pptId.value = 0
  curPpt = null
  if (subject.value) saveCtx({ subject: subject.value })
  phase.value = 'idle'; lecture.value = null; lvDone.value = null
  lvId.value = 0; taskId.value = 0; lectureId.value = 0
  clearInterval(ptimer)
}
function selPpt() {
  curPpt = ppts.value.find(p => p.id === pptId.value) || null
  if (pptId.value) saveCtx({ subject: subject.value || curPpt?.subject, ppt: pptId.value })
  phase.value ='idle'; lecture.value = null; lvDone.value = null
  lvId.value = 0; taskId.value = 0; lectureId.value = 0
  clearInterval(ptimer)
}

async function start() {
  if (!pptId.value) return ElMessage.warning('请先选择本课程下的 PPT')
  busy.value = true
  try {
    const d = await lessonApi.generate(pptId.value, {
      voice_id: cfg.voice, speed: speed.value, mode:'incremental' })
    lectureId.value = d.lecture_id
    if (d.need_review) { await enterReview(); return }
    taskId.value = d.task_id
    lvId.value = d.lesson_video_id || 0
    phase.value ='scripting'
    pollPhase()
  } catch (e) {
    ElMessage.error('任务提交失败：' + (e?.message ||'网络或服务异常'))
  } finally { busy.value = false }
}

/* 轮询 lecture 状态：queued/generating(未批)=出稿中；review=待审；已批渲染；ready=完成 */
let ptimer = null
function pollPhase() {
  clearInterval(ptimer)
  ptimer = setInterval(async () => {
    if (!lectureId.value) return
    try {
      const l = await lectureApi.get(lectureId.value)
      if (l.status ==='review') { clearInterval(ptimer); await enterReview() }
      else if (l.status ==='ready') {
        clearInterval(ptimer); phase.value ='done'
        lvDone.value = { total_duration: l.duration, reused_count: 0, rendered_count: (l.pages || []).length,
                         saved_ms: 0, storyboard: { pages: l.storyboard || [] }, pages: [] }
        await loadLectures()
      }
      else if (l.status ==='failed') { clearInterval(ptimer); phase.value ='idle'; ElMessage.error('生成失败，请重试') }
      else if (l.script_reviewed && phase.value !=='rendering') phase.value ='rendering'
    } catch (e) {}
  }, 4000)
}

async function enterReview() {
  phase.value ='review'
  lecture.value = await lectureApi.get(lectureId.value)
  lecture.value.pages.forEach(p => { p._dirty = false })
}

async function saveScript(p) {
  await lectureApi.putScript(lectureId.value, p.page_no, { script_text: p.script_text })
  p._dirty = false
  ElMessage.success(`第${p.page_no}页讲稿已保存`)
}

async function approve() {
  const dirty = (lecture.value?.pages || []).filter(p => p._dirty)
  if (dirty.length) return ElMessage.warning(`还有 ${dirty.length} 页修改未保存，请先逐页点"保存"`)
  busy.value = true
  try {
    const d = await lectureApi.approveScripts(lectureId.value)
    taskId.value = d.task_id
    phase.value ='rendering'
    ElMessage.success('审核通过，开始渲染视频')
    pollPhase()
  } finally { busy.value = false }
}

function onPlanDone(r) {
  if (r?.need_review) { enterReview(); return }
  if (r?.lesson_video_id) lvId.value = r.lesson_video_id
  reusePanel.value?.refresh()
}
function onFail(msg) { ElMessage.error('生成失败：' + (msg ||'查看管理端任务日志')) }

async function onComposed(lv) {
  lvDone.value = lv
  phase.value ='done'
  lectureId.value = (lv.storyboard?._meta?.lecture_id) || lectureId.value
  await loadLectures()
  reusePanel.value?.refresh(); reusePanel.value?.refreshGlobal()
  ElMessage.success(`成片完成：复用${lv.reused_count}页 / 新渲${lv.rendered_count}页`)
}

async function retryPage(page_no) {
  retryTarget.value = page_no
  regenTaskId.value = 0
  retrySpeedPct.value = speedPct.value
  retryForm.voice = cfg.voice
  retryForm.script_text = ''
  retryDlg.value = true
  // 预填当前页讲稿，方便教师只改不满意的句子
  const lid = lectureId.value || lvDone.value?.storyboard?._meta?.lecture_id
  if (lid) {
    try {
      const pages = await lectureApi.script(lid)
      const pg = (pages || []).find(p => p.page_no === page_no)
      if (pg) retryForm.script_text = pg.script_text || ''
    } catch { /* 拉取失败不阻塞重渲 */ }
  }
}

async function doRetryPage() {
  if (!retryTarget.value) return
  regenBusy.value = retryTarget.value
  try {
    const d = await lessonApi.regenPage(lvId.value, retryTarget.value, {
      script_text: retryForm.script_text.trim(),
      voice: retryForm.voice,
      speed: `${retrySpeedPct.value > 0 ? '+' : ''}${retrySpeedPct.value}%`
    })
    regenTaskId.value = d.task_id
    ElMessage.info(`第 ${retryTarget.value} 页重合成任务已提交（其余页不动）`)
  } catch (e) {
    ElMessage.error('重渲提交失败：' + (e?.message || '服务异常'))
  } finally { regenBusy.value = 0 }
}

async function onRegenDone() {
  regenTaskId.value = 0
  retryDlg.value = false
  ElMessage.success(`第 ${retryTarget.value} 页已重新合成，成片已更新`)
  if (phase.value === 'done' && lvId.value) {
    try {
      const s = await lessonApi.status(lvId.value)
      lvDone.value = { ...(lvDone.value || {}), ...s }
    } catch { /* 忽略刷新失败 */ }
  }
  pageProg.value?.refresh?.()
}

function onRegenFailed(msg) {
  regenTaskId.value = 0
  ElMessage.error('单页重合成失败：' + (msg || '查看任务日志'))
}

const stripItems = computed(() => {
  const tl = lvDone.value?.storyboard?.pages || []
  const states = lvDone.value?.pages || []
  return tl.map(t => {
    const st = states.find(s => s.page_no === t.page_no) || {}
    return { page_no: t.page_no, start_sec: t.start_sec, end_sec: t.end_sec,
             title: `第${t.page_no}页`, bullets: [], layout:'content',
             state: st.state ||'done' }
  })
})

async function loadLectures() {
  const all = await lectureApi.list()
  lectures.value = all.filter(l => l.owner_role ==='teacher')   // 后端已只回 ready
}
async function delLecture(id) {
  await lectureApi.del(id)
  ElMessage.success('视频已删除')
  if (lectureId.value === id) { phase.value ='idle'; lecture.value = null; lvDone.value = null }
  await loadLectures()
}

/* 预览 = 新窗口打开学习页（带返回按钮回本页） */
function openPreview(id) {
  if (!id) return
  openSingleWindow(`/student/learn/${id}?from=lecture`)
}

async function rebuild(row) {
  pptId.value = row.ppt_id
  lectureId.value = row.id
  const d = await lessonApi.generate(row.ppt_id, { mode:'incremental' })
  if (d.need_review) { await enterReview(); return }
  taskId.value = d.task_id; lvId.value = d.lesson_video_id || 0
  lectureId.value = d.lecture_id
  phase.value ='rendering'
  ElMessage.success('增量重生成已提交（未变化页直接复用）')
  pollPhase()
  await loadLectures()
}

async function audition(p) {
  const d = await lectureApi.preview(lectureId.value, p.page_no)
  p._audio = d.audio_url
}
function dl() { downloadUrl(`/api/lectures/${lectureId.value}/download`) }
</script>

<style scoped>
.page { height: 100%; }
.head { display: flex; justify-content: space-between; align-items: center; }
.sub { font-size: 13.5px; color: #94a3b8; margin: 6px 0 10px; }
.meta { display: flex; gap: 8px; margin: 10px 0; }
</style>
