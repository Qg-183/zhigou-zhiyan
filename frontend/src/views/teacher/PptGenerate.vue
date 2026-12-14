<template>
  <!-- PPT生成：按知识点一键生成课件；无PPT知识点优先展示，可直接跳转生成 -->
  <div class="zg-fill-page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">PPT 生成</h2>
        <p class="zg-page-sub">按知识点一键生成课件 · 无 PPT 的知识点优先展示 · 也可进入文本备课精细编排</p>
      </div>
      <div class="head-actions">
        <el-button size="small" @click="$router.push('/teacher/prepare')">文本备课生成 →</el-button>
        <el-button size="small" @click="load"><ZgIcon name="refresh" /> 刷新</el-button>
      </div>
    </div>

    <WorkflowStepper current="ppt" />

    <el-row class="zg-fill-panels" :gutter="16">
      <el-col :span="13">
        <div class="zg-card">
          <div class="toolbar">
            <el-select v-model="subject" size="small" style="width:150px" @change="onSubject">
              <el-option v-for="c in courses" :key="c.id" :label="c.name" :value="c.name" />
            </el-select>
            <el-input v-model="kw" size="small" placeholder="搜索知识点…" clearable style="width:200px" />
            <el-checkbox v-model="onlyEmpty" label="仅看无 PPT" />
            <el-tag size="small" type="warning" effect="plain">无 PPT {{ emptyCount }} 个</el-tag>
            <el-tag size="small" type="success" effect="plain">已有 PPT {{ nodes.length - emptyCount }} 个</el-tag>
          </div>
          <el-empty v-if="!filtered.length" description="没有匹配的知识点" :image-size="60">
            <el-button v-if="kw || onlyEmpty" size="small" @click="resetFilter">清除筛选</el-button>
            <el-button v-else size="small" type="primary" @click="$router.push('/teacher/graph')">去知识图谱查看</el-button>
          </el-empty>
          <div v-else class="kplist">
            <div v-for="n in filtered" :key="n.id" :id="`kp-${n.id}`" class="kp"
                 :class="{ focus: focusId === n.id }">
              <div class="kpmain">
                <span class="nm">{{ n.name }}</span>
                <el-tag v-if="!n.pages" size="small" type="warning" effect="plain">无 PPT</el-tag>
                <el-tag v-else size="small" type="success" effect="plain">已有 {{ n.pages }} 页</el-tag>
              </div>
              <el-button size="small" :type="n.pages ? 'default' : 'primary'"
                         @click="gen(n)">
                <ZgIcon name="page" /> {{ n.pages ? '重新生成PPT' : '生成PPT' }}
              </el-button>
            </div>
          </div>
        </div>
      </el-col>

      <el-col :span="11">
        <div class="zg-card">
          <div class="toolbar">
            <b>已生成 PPT（{{ ppts.length }}）</b>
            <el-button size="small" @click="loadPpts"><ZgIcon name="refresh" /> 刷新</el-button>
          </div>
          <el-empty v-if="!ppts.length" description="还没有生成过 PPT" :image-size="60">
            <el-button size="small" type="primary" @click="nodes.length && gen(nodes[0])">生成第一份 PPT</el-button>
          </el-empty>
          <div v-else class="pptlist">
            <div v-for="p in ppts" :key="p.id" class="prow">
              <span class="ptitle">{{ p.title }}</span>
              <el-tag size="small" effect="plain">{{ p.pages }} 页</el-tag>
              <el-button size="small" @click="$router.push(`/teacher/ppt/${p.id}`)">打开编辑</el-button>
            </div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-dialog v-model="dlg" :title="`生成知识点PPT · ${current?.name || ''}`" width="460px" :close-on-click-modal="false">
      <TaskProgress v-if="taskId" :task-id="taskId" @done="onDone" @failed="onFail" />
      <p class="tip">AI 将按知识点的定义、认知层级、难度与先修关系生成约 8 页课件（含知识点讲解、例题精讲与生活中的例子），完成后自动打开编辑器。</p>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import TaskProgress from '@/components/TaskProgress.vue'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import ZgIcon from '@/components/ZgIcon.vue'
import { lunaApi, assetApi, outlineApi, pptApi, courseApi } from '@/api'
import { saveCtx } from '@/utils/workflow'

const route = useRoute()
const router = useRouter()
const subject = ref(String(route.query.subject || ''))
const courses = ref([])
const nodes = ref([])
const ppts = ref([])
const kw = ref('')
const onlyEmpty = ref(false)
const focusId = ref(0)
const current = ref(null)
const taskId = ref(0)
const dlg = ref(false)
const busy = ref(false)
let focusTimer = null

const emptyCount = computed(() => nodes.value.filter(n => !n.pages).length)
const filtered = computed(() => {
  let list = nodes.value
  if (onlyEmpty.value) list = list.filter(n => !n.pages)
  if (kw.value) list = list.filter(n => n.name.includes(kw.value))
  return list
})

onMounted(async () => {
  courses.value = await courseApi.list()
  if (!subject.value) subject.value = courses.value[0]?.name || '计算机'
  await Promise.all([load(), loadPpts()])
  if (route.query.name) kw.value = String(route.query.name)
  focusId.value = Number(route.query.tag_id || 0)
  if (focusId.value) {
    nextTick(() => {
      document.getElementById(`kp-${focusId.value}`)?.scrollIntoView({ block: 'center' })
      if (focusTimer) clearTimeout(focusTimer)
      focusTimer = setTimeout(() => { focusId.value = 0 }, 4000)
    })
  }
})

async function load() {
  const d = await lunaApi.graph(subject.value)
  nodes.value = d.nodes || []
}
function onSubject() {
  kw.value = ''
  onlyEmpty.value = false
  focusId.value = 0
  load()
  loadPpts()
}
function resetFilter() { kw.value = ''; onlyEmpty.value = false }
async function loadPpts() {
  const all = await pptApi.list()
  ppts.value = all.filter(p => p.owner_role === 'teacher' && (!subject.value || p.subject === subject.value))
}

async function gen(n) {
  if (busy.value) return
  busy.value = true
  current.value = n
  try {
    const content = [
      `知识点：${n.name}`,
      n.desc || '',
      n.curriculum_code ? `课标条目：${n.curriculum_code}` : '',
      `认知层级：${n.level_name || '理解'}；难度：${Math.round((n.difficulty || 0.5) * 100)}%`
    ].filter(Boolean).join('\n')
    const asset = await assetApi.addText({ title: `知识点PPT：${n.name}`, content })
    const r = await outlineApi.genPptFromAsset(asset.asset_id, { page_hint: 8, tag_id: n.id, subject: subject.value })
    taskId.value = r.task_id
    dlg.value = true
  } catch { /* 拦截器提示 */ } finally {
    busy.value = false
  }
}

function onDone(result) {
  taskId.value = 0
  dlg.value = false
  loadPpts()
  if (result?.ppt_id) {
    saveCtx({ subject: subject.value, ppt: result.ppt_id })
    ElMessage.success('PPT 已生成，正在打开编辑器')
    router.push(`/teacher/ppt/${result.ppt_id}`)
  } else {
    ElMessage.success('PPT 已生成')
  }
}
function onFail(msg) {
  taskId.value = 0
  ElMessage.error('PPT 生成失败：' + (msg || '未知错误'))
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.head-actions { display: flex; gap: 8px; }
.toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.kplist { max-height: calc(100vh - 290px); overflow-y: auto; }
.kp { display: flex; align-items: center; justify-content: space-between; gap: 10px;
      padding: 8px 10px; border: 1px solid var(--zg-border); border-radius: 10px; margin-bottom: 8px; }
.kp.focus { border-color: var(--zg-primary); background: var(--zg-primary-soft); }
.kpmain { display: flex; align-items: center; gap: 8px; min-width: 0; }
.nm { font-size: 14.5px; font-weight: 600; color: #1e293b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pptlist { max-height: calc(100vh - 290px); overflow-y: auto; }
.prow { display: flex; align-items: center; gap: 8px; padding: 7px 0; border-bottom: 1px dashed var(--zg-border); }
.ptitle { flex: 1; font-size: 14px; color: #33415c; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tip { font-size: 13px; color: #64748b; line-height: 1.6; margin-top: 8px; }
</style>
