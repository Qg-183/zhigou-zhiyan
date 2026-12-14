<template>
  <!-- 页面12 薄弱知识清单页：清单卡片 + 跳转原视频/原PPT + 二次编辑 + 基于清单生成PPT和视频 -->
  <div>
    <div class="head">
      <div>
        <h2 class="zg-page-title">我的薄弱知识清单</h2>
        <p class="zg-page-sub">聚合答错知识点，已剔除掌握内容 · 每项可回链原视频/原PPT</p>
      </div>
      <div>
        <el-button @click="rebuild" :loading="busy"><ZgIcon name="refresh" /> 重新生成清单</el-button>
        <el-button @click="openExport('/api/exports/weakness')">导出错题解析 MD</el-button>
        <el-button type="warning" :disabled="!checked.length" @click="goFeynman">
          <ZgIcon name="film" /> 基于清单生成PPT和讲解视频（{{ checked.length }}个知识点）
        </el-button>
      </div>
    </div>
    <TaskProgress v-if="taskId" :task-id="taskId" @done="load" />

    <el-empty v-if="!list.length && !taskId" description="暂无薄弱知识点——继续完成习题，系统会自动定位你的盲区">
      <el-button size="small" @click="$router.push('/student')">去学习首页做题</el-button>
      <el-button size="small" type="primary" @click="rebuild">根据作答记录重新诊断</el-button>
    </el-empty>

    <el-row :gutter="14">
      <el-col v-for="w in list" :key="w.id" :span="8" style="margin-bottom:14px">
        <div class="zg-card witem">
          <el-checkbox v-model="sel[w.id]" @change="syncChecked" />
          <div class="wt">
            <b>{{ w.title }}</b>
            <el-tag size="small" :type="w.mastery === 'weak' ? 'danger' : 'warning'">
              {{ w.mastery === 'weak' ? '薄弱' : '改善中' }}</el-tag>
          </div>
          <div class="meta">
            <el-tag size="small" type="info">{{ w.subject }}</el-tag>
            <span>错误 {{ w.error_count }} 次</span>
          </div>
          <p class="digest"><ZgIcon name="pin" /> {{ w.digest }}</p>
          <div v-if="thetas[w.tag_id] !== undefined" class="theta">
            <span>掌握度</span>
            <el-progress :percentage="Math.round(thetas[w.tag_id].theta * 100)" :stroke-width="8" style="flex:1"
                         :color="thetaColor(thetas[w.tag_id].theta)" />
            <span class="ci">±{{ Math.round(thetas[w.tag_id].ci * 100) }}%</span>
          </div>
          <el-input v-if="editId === w.id" v-model="noteText" type="textarea" :rows="3"
                    placeholder="我的笔记（学生二次编辑）" />
          <p v-else-if="w.student_note" class="note"><ZgIcon name="memo" /> 我的笔记：{{ w.student_note }}</p>
          <div class="links">
            <el-button v-if="w.related_video" size="small" text type="primary"
                       @click="$router.push(`/student/learn/${w.related_video.id}`)">
              ▶ 回看讲解视频{{ w.related_page ? ` P${w.related_page}` : '' }}</el-button>
            <el-button v-if="w.related_ppt" size="small" text type="success"
                       @click="openPpt(w.related_ppt)"><ZgIcon name="page" /> 原PPT第{{ w.related_page || 1 }}页</el-button>
            <span style="flex:1"></span>
            <el-button size="small" text type="warning" @click="openVariant(w)"><ZgIcon name="flask" /> 变式练习</el-button>
            <el-button v-if="editId !== w.id" size="small" text @click="startEdit(w)">编辑</el-button>
            <el-button v-else size="small" text type="success" @click="saveNote(w)">保存</el-button>
            <el-popconfirm title="从清单移除该项？" @confirm="del(w.id)">
              <template #reference><el-button size="small" text type="danger">移除</el-button></template>
            </el-popconfirm>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- 变式练习弹窗（Sage） -->
    <el-dialog v-model="vdlg" :title="` 变式练习 · ${vitem?.title || ''}`" width="620px">
      <div class="vrow">
        <el-radio-group v-model="vkind" size="small" @change="doVariant">
          <el-radio-button value="param">同考点换数值</el-radio-button>
          <el-radio-button value="level">按我的水平调级</el-radio-button>
          <el-radio-button value="prereq">补先修基础</el-radio-button>
        </el-radio-group>
        <el-button size="small" :loading="vbusy" @click="doVariant">重新生成</el-button>
      </div>
      <div v-if="vq.length" class="vqs">
        <div v-for="(q, i) in vq" :key="i" class="vq">
          <b>{{ i + 1 }}.（{{ { single: '单选', blank: '填空', short: '简答' }[q.q_type] }}）{{ q.stem }}</b>
          <div v-if="q.options.length" class="vop">{{ q.options.join('　') }}</div>
          <p class="va"><ZgIcon name="checkc" /> 答案：{{ q.answer }}</p>
          <p class="ve"><ZgIcon name="bulb" /> {{ q.explanation }}</p>
        </div>
      </div>
      <el-empty v-else :image-size="50" description="AI 出题中或该知识点暂无法生成" />
    </el-dialog>

    <!-- 费曼生成确认：学生端不再提供音色下拉，统一使用默认女声 -->
    <el-dialog v-model="dlg" title=" 费曼输出：基于薄弱清单生成我的作品" width="460px" class="feynman-dlg">
      <p class="feynman-tip">
        已选 <b>{{ checked.length }}</b> 个薄弱知识点。系统将复用「AI PPT → 通俗讲解稿 → 时序对齐视频」
        完整流水线，为你的清单定制专属讲解视频（标记为学生作品，可获教师点评）。
      </p>
      <template #footer>
        <el-button @click="dlg = false">取消</el-button>
        <el-button type="warning" :loading="busy2" @click="doGenerate">开始生成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from'vue-router'
import { ElMessage } from'element-plus'
import TaskProgress from'@/components/TaskProgress.vue'
import { weaknessApi, workApi, sageApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'
import { openExport } from '@/utils/export'

const router = useRouter()
const list = ref([]); const sel = reactive({}); const checked = ref([])
const taskId = ref(0); const busy = ref(false); const busy2 = ref(false)
const editId = ref(0); const noteText = ref('')
const dlg = ref(false)
const DEFAULT_VOICE = 'zh-CN-XiaoxiaoNeural'
const thetas = ref({})           // tag_id -> {theta, ci}
const vdlg = ref(false); const vitem = ref(null); const vkind = ref('param')
const vq = ref([]); const vbusy = ref(false)

const thetaColor = t => t >= 0.7 ?'#22c55e' : t >= 0.45 ?'#f59e0b' :'#ef4444'

onMounted(async () => { await load() })
async function load() {
  list.value = await weaknessApi.my()
  const map = {}
  list.value.forEach(w => {
    if (sel[w.id] === undefined) sel[w.id] = true
    if (w.tag_id) map[w.tag_id] = { theta: w.theta, ci: w.theta_ci }
  })
  thetas.value = map
  syncChecked()
}
function openVariant(w) { vitem.value = w; vq.value = []; vdlg.value = true; doVariant() }
async function doVariant() {
  vbusy.value = true
  try {
    const d = await sageApi.variants({ weakness_id: vitem.value.id, variant: vkind.value, count: 3 })
    vq.value = d.questions || []
  } catch (e) { vq.value = [] } finally { vbusy.value = false }
}
function syncChecked() { checked.value = Object.keys(sel).filter(k => sel[k]).map(Number) }

async function rebuild() {
  busy.value = true
  try { const d = await weaknessApi.rebuild(); taskId.value = d.task_id }
  finally { busy.value = false }
}
function startEdit(w) { editId.value = w.id; noteText.value = w.student_note ||'' }
async function saveNote(w) {
  await weaknessApi.edit(w.id, { student_note: noteText.value })
  w.student_note = noteText.value; editId.value = 0
  ElMessage.success('笔记已保存')
}
async function del(id) { await weaknessApi.del(id); load() }
function openPpt(r) { router.push(`/teacher/ppt/${r.id}`) }

function goFeynman() { dlg.value = true }
async function doGenerate() {
  busy2.value = true
  try {
    const d = await workApi.generate({ weakness_ids: checked.value, voice: DEFAULT_VOICE })
    ElMessage.success('生成任务已提交（PPT→讲解稿→视频全流程），可在「我的作品」查看进度')
    dlg.value = false
    router.push('/student/works')
  } finally { busy2.value = false }
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; }
.witem { height: 100%; }
.wt { display: flex; justify-content: space-between; align-items: center; font-size: 16px; margin: 6px 0 4px; color: var(--zg-primary); }
.meta { font-size: 14px; color: #94a3b8; display: flex; gap: 8px; align-items: center; }
.digest { font-size: 15px; line-height: 1.8; color: #475569; background: #f5f8ff; border-radius: 6px; padding: 8px 10px; }
.theta { display: flex; align-items: center; gap: 10px; margin: 8px 0; font-size: 13px; color: #64748b; }
.theta .ci { color: #94a3b8; }
.vrow { display: flex; gap: 12px; align-items: center; margin-bottom: 12px; }
.vqs { max-height: 420px; overflow: auto; }
.vq { background: #f5f8ff; border-radius: 10px; padding: 10px 14px; margin-bottom: 10px; font-size: 14px; color: #1e293b; }
.vq b { line-height: 1.6; }
.vop { color: #475569; margin-top: 4px; font-size: 13.5px; }
.va { color: #15803d; margin-top: 6px; font-size: 14px; }
.ve { color: #64748b; font-size: 13.5px; }
.note { font-size: 14px; color: #7c3aed; }
.feynman-tip { font-size: 14.5px; color: #64748b; line-height: 1.85; margin: 2px 0 6px; }
.feynman-dlg :deep(.el-dialog__body) { padding-top: 10px; padding-bottom: 6px; }
@media (max-width: 576px) {
  .head { flex-direction: column; gap: 10px; }
  .feynman-tip { font-size: 14px; }
}
.links { display: flex; align-items: center; gap: 2px; flex-wrap: wrap; }
</style>
