<template>
  <!-- 页面3 知识点备课页（流程A入口）：文本/文档/手写拍照 → AI大纲(可拖拽编辑) → 生成PPT → 在线预览 -->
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
          <span class="save-hint">{{ savedHint }}</span>
        </div>
        <el-alert v-if="draftRestored" type="info" :closable="false" show-icon class="draft-tip">
          <template #title>
            已恢复上次未提交的备课内容
            <el-button text size="small" type="primary" @click="discardDraft">清空草稿</el-button>
          </template>
        </el-alert>
        <b>① 输入知识点内容</b>
        <el-tabs v-model="tab" style="margin-top:8px">
          <el-tab-pane label="文本粘贴" name="text">
            <el-input v-model="text" type="textarea" :rows="10"
              placeholder="粘贴知识点文本，例如：&#10;二分查找的前提是有序数组；每次将搜索区间折半…&#10;时间复杂度 O(log n)，公式 T(n)=T(n/2)+O(1)" />
          </el-tab-pane>
          <el-tab-pane label="文档导入" name="doc">
            <el-upload drag :auto-upload="false" :on-change="onDoc" accept=".txt,.md,.docx" :show-file-list="false">
              <el-icon size="40"><Document /></el-icon>
              <div>拖拽 / 点击上传 .txt .md .docx</div>
            </el-upload>
            <div v-if="docName" class="okname"><ZgIcon name="page" /> {{ docName }}（已解析 {{ docChars }} 字）</div>
          </el-tab-pane>
          <el-tab-pane label="手写拍照" name="hw">
            <el-upload drag :auto-upload="false" :on-change="onHw" accept="image/*">
              <el-icon size="40"><Camera /></el-icon>
              <div>上传手写讲义照片（PaddleOCR本地识别 + 大模型规整）</div>
            </el-upload>
            <div v-if="hw.raw_text !== null" class="hwbox">
              <div class="row">
                <el-tag size="small" :type="hw.need_review ? 'warning' : 'success'">
                  OCR置信度 {{ (hw.avg_confidence * 100).toFixed(0) }}%</el-tag>
                <span v-if="hw.need_review" style="color:#e6a23c;font-size: 14px"><ZgIcon name="warn" /> 置信度偏低，已弹窗提醒人工修正</span>
              </div>
              <el-input v-model="hw.normalized" type="textarea" :rows="5" placeholder="规整后标准文本（可人工修正）" />
            </div>
          </el-tab-pane>
        </el-tabs>
        <el-button type="primary" style="width:100%;margin-top:10px" :loading="busy1" @click="genOutline">
          ② AI 生成可编辑大纲
        </el-button>
      </div>
    </el-col>

    <el-col :span="14">
      <div class="zg-card">
        <div class="head">
          <b>③ 知识导图（框架先行 · 点击节点看详细知识点 · 可拖拽编辑）</b>
          <el-button v-if="outlineId" size="small" type="success" :loading="busy2" :disabled="filling" @click="genPpt">
            ④ 生成 PPT →
          </el-button>
        </div>
        <OutlineTree v-if="tree.length" :tree="tree" :filling="filling" @save="saveTree" />
        <el-empty v-else description="左侧输入内容后生成大纲" :image-size="70">
          <el-button size="small" @click="tab = 'doc'">上传文档</el-button>
          <el-button size="small" type="primary" @click="demoFill">填入示例内容</el-button>
        </el-empty>
      </div>

      <div v-if="pptTask" class="zg-card">
        <TaskProgress :task-id="pptTask" @done="onPptDone" />
      </div>

      <div v-if="ppt" class="zg-card">
        <div class="head">
          <b>⑤ PPT 在线预览</b>
          <div>
            <el-button size="small" @click="$router.push(`/teacher/ppt/${ppt.id}`)"><ZgIcon name="edit" /> 进入在线编辑</el-button>
            <el-button size="small" type="primary" @click="dl"><ZgIcon name="download" /> 下载 .pptx</el-button>
            <el-button size="small" type="warning" @click="toLecture"><ZgIcon name="film" /> 生成讲解视频</el-button>
          </div>
        </div>
        <PptPreview :pages="ppt.pages" :subject="ppt.subject" />
      </div>
    </el-col>

    <!-- 手写识别低置信度弹窗：人工修正 -->
    <el-dialog v-model="hwDlg" title=" 手写识别置信度较低，请人工核对修正" width="640px">
      <p style="font-size: 14px;color:#94a3b8">左：OCR原始识别　右：大模型规整结果（可直接编辑，修正后作为PPT生成输入）</p>
      <el-row :gutter="10">
        <el-col :span="12"><el-input v-model="hw.raw_text" type="textarea" :rows="9" readonly /></el-col>
        <el-col :span="12"><el-input v-model="hw.normalized" type="textarea" :rows="9" /></el-col>
      </el-row>
      <template #footer><el-button type="primary" @click="hwDlg = false">采用修正文本</el-button></template>
    </el-dialog>
  </el-row>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from'vue-router'
import { ElMessage, ElMessageBox } from'element-plus'
import OutlineTree from'@/components/OutlineTree.vue'
import PptPreview from'@/components/PptPreview.vue'
import TaskProgress from'@/components/TaskProgress.vue'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import { assetApi, outlineApi, pptApi, chunkUploadVideo, courseApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'
import { downloadUrl } from '@/utils/singleWindow'
import { saveCtx } from '@/utils/workflow'
import { setAiContext } from '@/utils/aiContext'

const route = useRoute()
const router = useRouter()
const tab = ref('text'); const text = ref(''); const busy1 = ref(false); const busy2 = ref(false)
const courses = ref([]); const subject = ref('')
const docName = ref(''); const docChars = ref(0)
const assetId = ref(0)
const tree = ref([]); const outlineId = ref(0)
const filling = ref(false)   // 框架已出、DeepSeek内容填充中（导图先展示骨架）
const ppt = ref(null); const pptTask = ref(0)
const hw = reactive({ raw_text: null, normalized:'', avg_confidence: 0, need_review: false })
const hwDlg = ref(false)
const draftRestored = ref(false); const savedHint = ref('')

/* ---------- 本地草稿：输入内容自动暂存，离开页面不丢 ---------- */
const DRAFT_KEY = 'zg_draft_prepare'
let saveTimer = null
function collectDraft() {
  return { subject: subject.value, tab: tab.value, text: text.value,
           hw: { raw_text: hw.raw_text, normalized: hw.normalized,
                 avg_confidence: hw.avg_confidence, need_review: hw.need_review },
           assetId: assetId.value, ts: Date.now() }
}
function persistDraft() {
  try { localStorage.setItem(DRAFT_KEY, JSON.stringify(collectDraft())) } catch { /* ignore */ }
}
function scheduleSave() {
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => {
    if (text.value.trim() || hw.normalized?.trim()) {
      persistDraft()
      savedHint.value = `草稿已自动暂存 ${new Date().toLocaleTimeString('zh-CN', { hour12: false })}`
    } else { savedHint.value = '' }
  }, 600)
}
function restoreDraft() {
  let d = null
  try { d = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null') } catch { d = null }
  if (!d) return
  if (d.subject) subject.value = d.subject
  if (d.text) text.value = d.text
  if (d.hw?.normalized) Object.assign(hw, d.hw)
  if (d.assetId) assetId.value = d.assetId
  if (d.tab) tab.value = d.tab
  if (text.value.trim() || hw.normalized?.trim()) {
    draftRestored.value = true
    savedHint.value = `已恢复 ${d.ts ? new Date(d.ts).toLocaleString('zh-CN', { hour12: false }) : ''} 的本地草稿`
  }
}
function discardDraft() {
  clearTimeout(saveTimer)
  try { localStorage.removeItem(DRAFT_KEY) } catch { /* ignore */ }
  draftRestored.value = false; savedHint.value = ''
  text.value = ''; Object.assign(hw, { raw_text: null, normalized:'', avg_confidence: 0, need_review: false })
  ElMessage.success('本地草稿已清空')
}
watch([text, () => hw.normalized, subject, tab], scheduleSave)

/* 有输入但还没生成大纲就离开 → 提醒（草稿已存，不阻塞用户） */
onBeforeRouteLeave(async () => {
  const hasInput = text.value.trim() || hw.normalized?.trim()
  if (!hasInput || outlineId.value) return true
  try {
    await ElMessageBox.confirm('当前备课内容还没生成大纲，离开后可凭本地草稿继续。确定离开？', '未保存提醒',
      { confirmButtonText: '确定离开', cancelButtonText: '留在此页', type: 'warning' })
    return true
  } catch { return false }
})

onMounted(async () => {
  courses.value = await courseApi.list()
  const qs = String(route.query.subject || '')
  subject.value = courses.value.some(c => c.name === qs) ? qs : (courses.value[0]?.name || '')
  // 流程条带参进入：直接恢复大纲 / 课件，减少重复操作
  const qo = Number(route.query.outline || 0)
  if (qo) {
    outlineId.value = qo
    try { const tr = await outlineApi.tree(qo); tree.value = tr.tree || [] } catch { /* 大纲可能已删 */ }
  }
  const qp = Number(route.query.ppt || 0)
  if (qp) { try { ppt.value = await pptApi.get(qp) } catch { /* ignore */ } }
  restoreDraft()
  setAiContext({ path: route.path, title: subject.value || '知识点备课',
                 detail: `教师正在备课${text.value ? '，已输入 ' + text.value.length + ' 字知识点文本' : ''}` })
})
watch([tree, outlineId, subject], () => {
  setAiContext({ path: route.path, title: subject.value || '知识点备课',
                 detail: `教师正在备课：${outlineId.value ? '大纲 #' + outlineId.value : '尚未生成大纲'}` })
})

function demoFill() {
  tab.value = 'text'
  text.value = '二分查找：前提是数组有序；每次取中间元素比较，把搜索区间折半；时间 O(log n)，空间 O(1)。易错点：区间开闭与 mid 越界。'
}

async function onDoc(file) {
  const fd = new FormData(); fd.append('file', file.raw); fd.append('title', file.name)
  const d = await assetApi.addDoc(fd)
  assetId.value = d.asset_id; docName.value = file.name; docChars.value = d.chars
  ElMessage.success(`文档解析完成，共 ${d.chars} 字`)
}

async function onHw(file) {
  const fd = new FormData(); fd.append('file', file.raw)
  const d = await assetApi.handwriting(fd)
  Object.assign(hw, d)
  assetId.value = d.asset_id
  if (d.need_review) hwDlg.value = true      // 置信度低 → 弹窗提醒人工修正
  else ElMessage.success('手写识别与规整完成')
}

async function genOutline() {
  if (!subject.value) return ElMessage.warning('请先选择课程')
  // 取当前输入源内容
  let srcId = assetId.value
  if (tab.value ==='text') {
    if (!text.value.trim()) return ElMessage.warning('请输入知识点文本')
    const d = await assetApi.addText({ title:'备课素材', content: text.value })
    srcId = d.asset_id; assetId.value = srcId
  } else if (tab.value ==='hw') {
    if (!hw.normalized.trim()) return ElMessage.warning('请先上传手写讲义')
    const d = await assetApi.addText({ title:'手写讲义', content: hw.normalized })
    srcId = d.asset_id
  }
  if (!srcId) return ElMessage.warning('请先上传内容')
  busy1.value = true
  try {
    const d = await assetApi.structure(srcId, { subject: subject.value })   // 异步任务：LLM结构化生成大纲
    await pollOutline(d, srcId)
  } finally { busy1.value = false }
}

async function pollOutline(d, srcId) {
  // structure 是异步任务（两段式）：
  // ① Kimi 知识框架保存后（进度≥35）导图即可展示骨架 —— 用户第一时间看到框架
  // ② DeepSeek 内容填充期间 filling=true，节点显示"内容填充中"
  // ③ 任务完成刷新一次，详细内容全部就位
  const { taskApi } = await import('@/api')
  let t = null, shown = false
  outlineId.value = d.outline_id
  saveCtx({ subject: subject.value, outline: d.outline_id })
  for (let i = 0; i < 120; i++) {
    t = await taskApi.get(d.task_id)
    if (t.status ==='failed') return ElMessage.error('大纲生成失败：' + t.error_msg)
    // 框架落库后先拉一次树（content可能尚空，组件按节点显示填充状态）
    if (!shown && t.progress >= 32) {
      try {
        const tr = await outlineApi.tree(d.outline_id)
        if (tr.tree.length) { tree.value = tr.tree; shown = true; filling.value = t.status !=='done' }
      } catch { /* 框架还没落库，忽略本轮 */ }
    }
    if (t.status ==='done') break
    await new Promise(r => setTimeout(r, 2000))
  }
  filling.value = false
  if (t?.status !=='done') return ElMessage.warning('大纲生成中，请稍后在备课记录查看')
  const tr = await outlineApi.tree(d.outline_id)
  tree.value = tr.tree
  ElMessage.success('知识框架+详细内容已生成，可拖拽调整后生成PPT')
}

async function saveTree(nodes) {
  await outlineApi.saveTree(outlineId.value, nodes)
  const tr = await outlineApi.tree(outlineId.value)
  tree.value = tr.tree
  ElMessage.success('大纲结构已保存')
}

async function genPpt() {
  if (!outlineId.value) return
  if (!subject.value) return ElMessage.warning('请先选择课程')
  busy2.value = true
  try {
    const d = await outlineApi.genPptFromOutline(outlineId.value, { page_hint: 10, subject: subject.value })
    pptTask.value = d.task_id
  } finally { busy2.value = false }
}

async function onPptDone(result) {
  ppt.value = await pptApi.get(result.ppt_id)
  if (result?.ppt_id) saveCtx({ subject: subject.value, outline: outlineId.value, ppt: result.ppt_id })
  ElMessage.success('PPT 生成完成，可在线预览编辑')
}

function dl() { downloadUrl(`/api/ppts/${ppt.value.id}/download`) }
function toLecture() { router.push({ path:'/teacher/lecture', query: { ppt: ppt.value.id } }) }
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.course-row { display: flex; align-items: center; gap: 10px; margin-bottom: 10px;
  padding-bottom: 10px; border-bottom: 1px dashed var(--zg-border); }
.save-hint { margin-left: auto; font-size: 12.5px; color: var(--zg-text-sub); }
.draft-tip { margin-bottom: 10px; }
.draft-tip :deep(.el-alert__title) { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.okname { margin-top: 8px; color: #14603f; font-size: 13px; }
.hwbox { margin-top: 10px; }
.hwbox .row { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
</style>
