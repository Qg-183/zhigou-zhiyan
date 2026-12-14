<template>
  <!-- 课程管理：教师创建课程 → AI 自动生成知识点与独立知识图谱 → 可继续调整 -->
  <div class="zg-fill-page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">课程管理</h2>
        <p class="zg-page-sub">按课程隔离知识点与知识图谱 · AI 先自动生成，教师可在图谱中调整</p>
      </div>
      <div class="head-actions">
        <el-button size="small" @click="load"><ZgIcon name="refresh" /> 刷新</el-button>
        <el-button type="primary" size="small" @click="openCreate">+ 创建课程</el-button>
      </div>
    </div>

    <div class="grid">
      <div v-for="c in list" :key="c.id" class="course zg-card">
        <div class="ctop">
          <div>
            <b class="cname">{{ c.name }}</b>
            <el-tag size="small" :type="c.status === 'ready' ? 'success' : c.status === 'failed' ? 'danger' : 'warning'">
              {{ c.status === 'ready' ? '已就绪' : c.status === 'failed' ? '生成失败' : 'AI生成中' }}
            </el-tag>
          </div>
          <el-button size="small" @click="openEdit(c)">课程说明</el-button>
        </div>
        <p class="cdesc">{{ c.description || '暂无课程说明' }}</p>
        <div class="cstats">
          <span>知识点 <b>{{ c.tags }}</b></span>
          <span>关系 <b>{{ c.relations }}</b></span>
          <span :class="{ warn: c.no_ppt > 0 }">缺PPT <b>{{ c.no_ppt }}</b></span>
          <span>发布 <b>v{{ c.published_version || 0 }}</b></span>
        </div>
        <div class="cactions">
          <el-button size="small" @click="$router.push({ path: '/teacher/graph', query: { subject: c.name } })">查看图谱</el-button>
          <el-button size="small" @click="$router.push({ path: '/teacher/ppt-generate', query: { subject: c.name } })">PPT生成</el-button>
          <el-button size="small" type="warning" plain :disabled="!c.no_ppt"
                     @click="fill(c)">一键补齐PPT</el-button>
        </div>
      </div>
      <el-empty v-if="!list.length" description="还没有课程，先创建一个" :image-size="70" />
    </div>

    <el-dialog v-model="dlg" title="创建课程" width="480px" :close-on-click-modal="false">
      <el-form label-width="90px">
        <el-form-item label="课程名称"><el-input v-model="form.name" maxlength="32" placeholder="如：数据结构与算法" /></el-form-item>
        <el-form-item label="课程说明">
          <el-input v-model="form.description" type="textarea" :rows="3" maxlength="255" placeholder="课程范围、目标学生等，AI 会据此规划知识点" />
        </el-form-item>
        <el-form-item label="知识点数">
          <el-input-number v-model="form.count" :min="6" :max="40" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dlg = false">取消</el-button>
        <el-button type="primary" :loading="busy" @click="create">AI 生成课程与图谱</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="fillDlg" title="一键补齐PPT" width="460px" :close-on-click-modal="false">
      <TaskProgress v-if="fillTaskId" :task-id="fillTaskId" @done="onFillDone" @failed="onFillFail" />
      <p class="tip">系统会按知识点串行生成 PPT，避免模型限流；完成后可到「PPT生成」查看。</p>
    </el-dialog>

    <el-dialog v-model="editDlg" title="课程说明" width="440px">
      <el-input v-model="editForm.description" type="textarea" :rows="4" maxlength="255" />
      <template #footer>
        <el-button @click="editDlg = false">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="taskDlg" :title="`AI 生成课程 · ${creatingName}`" width="460px" :close-on-click-modal="false">
      <TaskProgress v-if="taskId" :task-id="taskId" @done="onDone" @failed="onFail" />
      <p class="tip">AI 正在规划知识点并自动完成知识图谱连线，完成后课程状态变为「已就绪」。</p>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import TaskProgress from '@/components/TaskProgress.vue'
import ZgIcon from '@/components/ZgIcon.vue'
import { courseApi } from '@/api'

const list = ref([])
const dlg = ref(false)
const busy = ref(false)
const form = ref({ name: '', description: '', count: 16 })
const editDlg = ref(false)
const editForm = ref({ id: 0, description: '' })
const taskDlg = ref(false)
const taskId = ref(0)
const creatingName = ref('')
const fillDlg = ref(false)
const fillTaskId = ref(0)

onMounted(load)
async function load() { list.value = await courseApi.list() }

function openCreate() {
  form.value = { name: '', description: '', count: 16 }
  dlg.value = true
}
async function create() {
  if (!form.value.name.trim()) return ElMessage.warning('请填写课程名称')
  busy.value = true
  try {
    const r = await courseApi.create(form.value)
    dlg.value = false
    creatingName.value = form.value.name
    taskId.value = r.task_id
    taskDlg.value = true
    load()
  } finally { busy.value = false }
}
function onDone() {
  taskId.value = 0
  taskDlg.value = false
  ElMessage.success('课程与知识图谱已生成')
  load()
}
function onFail(msg) {
  taskId.value = 0
  ElMessage.error('课程生成失败：' + (msg || '未知错误'))
  load()
}

function openEdit(c) {
  editForm.value = { id: c.id, description: c.description }
  editDlg.value = true
}
async function saveEdit() {
  await courseApi.update(editForm.value.id, { description: editForm.value.description })
  editDlg.value = false
  load()
}
async function fill(c) {
  await ElMessageBox.confirm(
    `将为「${c.name}」缺 PPT 的 ${c.no_ppt} 个知识点批量派发 PPT 生成任务，是否继续？`,
    '一键补齐PPT', { type: 'warning' })
  const r = await courseApi.fillPpts(c.id)
  if (r.task_id) {
    fillTaskId.value = r.task_id
    fillDlg.value = true
  } else {
    ElMessage.success(r.message || '所有知识点都已有 PPT')
  }
  load()
}
function onFillDone() {
  fillTaskId.value = 0
  fillDlg.value = false
  ElMessage.success('PPT 补齐任务已完成')
  load()
}
function onFillFail(msg) {
  fillTaskId.value = 0
  ElMessage.error('PPT 补齐失败：' + (msg || '未知错误'))
  load()
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.head-actions { display: flex; gap: 8px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(330px, 1fr)); gap: 14px; }
.course { padding: 16px 18px; }
.ctop { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.cname { font-size: 17px; color: #1e293b; margin-right: 8px; }
.cdesc { font-size: 13.5px; color: #64748b; margin: 10px 0; min-height: 38px; line-height: 1.5; }
.cstats { display: flex; gap: 14px; flex-wrap: wrap; font-size: 13.5px; color: #64748b; }
.cstats b { color: #1e293b; }
.cstats .warn b { color: #ef4444; }
.cactions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
.tip { font-size: 13px; color: #64748b; line-height: 1.6; margin-top: 8px; }
</style>
