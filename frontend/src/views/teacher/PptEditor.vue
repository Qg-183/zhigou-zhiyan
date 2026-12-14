<template>
  <!-- 页面5 PPT在线编辑页：左=分页缩略栏，中=画布预览，右=属性面板 -->
  <div class="zg-fill-page" v-if="ppt">
    <div class="head">
      <el-input v-model="ppt.title" style="width:320px" @change="saveMeta" />
      <div>
        <el-tag v-if="dirty" size="small" type="warning" effect="plain">有未保存修改</el-tag>
        <el-select v-model="ppt.template" size="small" style="width:120px" @change="saveMeta">
          <el-option label="计算机模板" value="cs" /><el-option label="数学模板" value="math" />
          <el-option label="物理模板" value="physics" /><el-option label="化学模板" value="chemistry" />
        </el-select>
        <el-button size="small" @click="addPage">+ 加页</el-button>
        <el-button size="small" type="success" :loading="busy" @click="rerender"><ZgIcon name="refresh" /> 重渲染 .pptx</el-button>
        <el-button size="small" type="primary" @click="dl"><ZgIcon name="download" /> 下载</el-button>
      </div>
    </div>

    <WorkflowStepper current="ppt" />

    <el-alert v-if="pageDraft" type="warning" :closable="false" show-icon class="draft-tip">
      <template #title>
        检测到第 {{ pageDraft.page_no }} 页有本地草稿（{{ pageDraft.ts }}）
        <el-button text size="small" type="primary" @click="restorePageDraft">恢复</el-button>
        <el-button text size="small" @click="dropPageDraft">丢弃</el-button>
      </template>
    </el-alert>

    <el-row class="zg-fill-panels" :gutter="12">
      <!-- 分页预览侧边栏 -->
      <el-col :span="5">
        <div class="zg-card pages">
          <div v-for="(p, i) in ppt.pages" :key="i" class="thumb" :class="{ on: i === idx }" @click="idx = i">
            <b>{{ i + 1 }}</b>
            <span>{{ p.title || p.layout }}</span>
            <el-icon class="del" @click.stop="delPage(i + 1)"><Close /></el-icon>
          </div>
        </div>
      </el-col>

      <!-- 中间画布 -->
      <el-col :span="11">
        <div class="zg-card"><PptPreview :pages="ppt.pages" :subject="ppt.template" :start="idx + 1" /></div>
      </el-col>

      <!-- 右侧属性面板 -->
      <el-col :span="8">
        <div class="zg-card">
          <b>属性面板 · 第 {{ idx + 1 }} 页</b>
          <el-form label-position="top" size="default" style="margin-top:8px">
            <el-form-item label="版式">
              <el-select v-model="cur.layout" style="width:100%">
                <el-option v-for="l in LAYOUTS" :key="l.v" :label="l.n" :value="l.v" />
              </el-select>
            </el-form-item>
            <el-form-item label="标题"><el-input v-model="cur.title" /></el-form-item>
            <el-form-item label="正文要点（每行一条）">
              <el-input v-model="bulletsText" type="textarea" :rows="6" />
            </el-form-item>
            <el-form-item label="LaTeX 公式（KaTeX实时预览）">
              <el-input v-model="cur.formula" placeholder="如 T(n)=T(n/2)+O(1)" />
              <Katex v-if="cur.formula" :tex="cur.formula" />
            </el-form-item>
            <el-form-item label="配图建议"><el-input v-model="cur.image_suggestion" /></el-form-item>
            <el-form-item label="知识点标签"><el-input v-model="cur.tag" /></el-form-item>
            <el-button type="primary" style="width:100%" :loading="busy" @click="savePage">保存本页</el-button>
          </el-form>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PptPreview from'@/components/PptPreview.vue'
import Katex from'@/components/Katex.vue'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import { pptApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'
import { downloadUrl } from '@/utils/singleWindow'
import { saveCtx } from '@/utils/workflow'
import { setAiContext } from '@/utils/aiContext'

const route = useRoute()
const ppt = ref(null); const idx = ref(0); const busy = ref(false)
const LAYOUTS = [
  { v:'cover', n:'封面' }, { v:'toc', n:'目录' }, { v:'section', n:'章节页' },
  { v:'content', n:'内容页' }, { v:'formula', n:'公式页' }, { v:'example', n:'例题页' }, { v:'summary', n:'总结页' }]

/* ---------- 未保存提醒 + 本地草稿（防止切页/误关丢编辑） ---------- */
const dirty = ref(false); const ready = ref(false)
const baseline = ref(''); const pageDraft = ref(null)
let draftTimer = null
const DRAFT_KEY = () => `zg_draft_ppt_${route.params.id}`

onMounted(async () => {
  ppt.value = await pptApi.get(route.params.id)
  baseline.value = sig(); ready.value = true
  saveCtx({ ppt: +route.params.id, subject: ppt.value.subject })
  readDraft()
  syncAi()
  window.addEventListener('beforeunload', onBeforeUnload)
})
onBeforeUnmount(() => { clearTimeout(draftTimer); window.removeEventListener('beforeunload', onBeforeUnload) })

const cur = computed(() => ppt.value?.pages[idx.value] || {})
const bulletsText = computed({
  get: () => (cur.value.bullets || []).join('\n'),
  set: v => { cur.value.bullets = v.split('\n').filter(x => x.trim()) }
})
function sig() {
  const c = cur.value || {}
  return JSON.stringify([c.layout, c.title, c.bullets, c.formula, c.image_suggestion, c.tag])
}
function syncAi() {
  setAiContext({ path: route.path, title: ppt.value?.title || 'PPT 编辑',
                 detail: `教师正在编辑 PPT 第 ${idx.value + 1} 页「${cur.value?.title || ''}」` })
}

/* 切页：先把上一页草稿落本地，再重置基线，避免"翻页"被误判成"改动" */
let prevIdx = 0
watch(idx, n => {
  if (ready.value && dirty.value) persistDraft(prevIdx + 1)
  prevIdx = n
  baseline.value = sig()
  dirty.value = false
  clearTimeout(draftTimer)
  syncAi()
})
watch(sig, now => {
  if (!ready.value) return
  dirty.value = now !== baseline.value
  if (!dirty.value) return
  clearTimeout(draftTimer)
  draftTimer = setTimeout(() => persistDraft(), 1000)
})

/* 草稿按页保存为 {页号: {data,ts}}，切页不会互相覆盖 */
function draftMap() {
  try { return JSON.parse(localStorage.getItem(DRAFT_KEY()) || '{}') || {} } catch { return {} }
}
function persistDraft(pageNo = idx.value + 1) {
  const p = ppt.value?.pages?.[pageNo - 1]
  if (!p) return
  const map = draftMap()
  map[pageNo] = {
    data: { layout: p.layout, title: p.title, bullets: [...(p.bullets || [])],
            formula: p.formula, image_suggestion: p.image_suggestion, tag: p.tag },
    ts: Date.now()
  }
  try { localStorage.setItem(DRAFT_KEY(), JSON.stringify(map)) } catch { /* ignore */ }
}
function readDraft() {
  const entries = Object.entries(draftMap()).filter(([, v]) => v?.data)
  if (!entries.length) { pageDraft.value = null; return }
  entries.sort((a, b) => (b[1].ts || 0) - (a[1].ts || 0))
  const [no, v] = entries[0]
  pageDraft.value = { page_no: +no, data: v.data,
                      ts: new Date(v.ts || Date.now()).toLocaleString('zh-CN', { hour12: false }) }
}
function restorePageDraft() {
  const d = pageDraft.value
  if (!d) return
  idx.value = Math.min(Math.max(d.page_no - 1, 0), (ppt.value.pages.length || 1) - 1)
  Object.assign(cur.value, d.data)
  dirty.value = true
  ElMessage.success(`已恢复第 ${d.page_no} 页草稿，记得点「保存本页」`)
}
function dropPageDraft() {
  if (!pageDraft.value) return
  const map = draftMap(); delete map[pageDraft.value.page_no]
  try { localStorage.setItem(DRAFT_KEY(), JSON.stringify(map)) } catch { /* ignore */ }
  pageDraft.value = null
}

function onBeforeUnload(e) {
  if (!dirty.value) return
  e.preventDefault(); e.returnValue = ''
}

/* 离开前：保存 / 放弃 / 留下，三选一 */
onBeforeRouteLeave(async () => {
  if (!dirty.value) return true
  try {
    await ElMessageBox.confirm('当前页有未保存的修改，离开前要保存吗？', '未保存提醒', {
      confirmButtonText: '保存并离开', cancelButtonText: '放弃修改',
      distinguishCancelAndClose: true, type: 'warning' })
    await savePage()
    return true
  } catch (action) {
    return action === 'cancel'   // 选择放弃 → 放行；关闭弹窗 → 留在本页
  }
})

async function saveMeta() {
  await pptApi.update(ppt.value.id, { title: ppt.value.title, template: ppt.value.template })
  ElMessage.success('已保存')
}
async function savePage() {
  busy.value = true
  try {
    await pptApi.updPage(ppt.value.id, idx.value + 1, {
      layout: cur.value.layout, title: cur.value.title, bullets: cur.value.bullets,
      formula: cur.value.formula, image_suggestion: cur.value.image_suggestion,
      tag: cur.value.tag })
    dirty.value = false
    baseline.value = sig()
    const map = draftMap(); delete map[idx.value + 1]
    try {
      if (Object.keys(map).length) localStorage.setItem(DRAFT_KEY(), JSON.stringify(map))
      else localStorage.removeItem(DRAFT_KEY())
    } catch { /* ignore */ }
    readDraft()
    ElMessage.success('本页已保存，记得重渲染 .pptx')
  } finally { busy.value = false }
}
async function addPage() {
  await pptApi.addPage(ppt.value.id, { layout:'content', title:'新页面', bullets: ['要点一'] })
  ppt.value = await pptApi.get(ppt.value.id)
}
async function delPage(no) {
  await pptApi.delPage(ppt.value.id, no)
  ppt.value = await pptApi.get(ppt.value.id)
  idx.value = Math.min(idx.value, ppt.value.pages.length - 1)
}
async function rerender() {
  busy.value = true
  try {
    const d = await pptApi.render(ppt.value.id)
    ppt.value.file_url = d.file_url
    ElMessage.success('真实 .pptx 已重新生成')
  } finally { busy.value = false }
}
function dl() { downloadUrl(`/api/ppts/${ppt.value.id}/download`) }
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.head > div { display: flex; gap: 8px; align-items: center; }
.draft-tip { margin-bottom: 12px; }
.draft-tip :deep(.el-alert__title) { display: flex; align-items: center; gap: 6px; font-size: 13px; }

/* 三栏工作区：占满视口剩余高度，各栏独立滚动（不出现整页双滚动条） */
:deep(.zg-fill-panels) { align-items: stretch; }
:deep(.zg-fill-panels > .el-col) { min-height: 0; }
:deep(.zg-fill-panels > .el-col > .zg-card) { min-height: 0; height: 100%; overflow-y: auto; }
.pages { height: 100%; max-height: none; overflow-y: auto; padding: 10px; }
.thumb { position: relative; border: 2px solid transparent; border-radius: 8px; padding: 8px 12px;
  cursor: pointer; display: flex; gap: 8px; align-items: center; color: #475569; }
.thumb b { color: var(--zg-primary-light); }
.thumb:hover { background: #eef2fa; }
.thumb.on { border-color: var(--zg-primary-light); background: #e8f0fe; }
.thumb .del { position: absolute; right: 8px; color: #cbd5e1; }
.thumb .del:hover { color: #ef4444; }
</style>
