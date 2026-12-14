<template>
  <!-- 页面7 习题管理页：AI出题预览/增删改/绑定知识点/发布班级 -->
  <div class="zg-fill-page">
  <WorkflowStepper current="quiz" />
  <el-row class="zg-fill-panels" :gutter="16">
    <el-col :span="8">
      <div class="zg-card">
        <b>基于 PPT 自动生成习题</b>
        <el-form label-width="90px" style="margin-top:10px">
          <el-form-item label="选择PPT">
            <el-select v-model="pptId" filterable style="width:100%">
              <el-option v-for="p in ppts" :key="p.id" :label="p.title" :value="p.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="单选题"><el-input-number v-model="cfg.single" :min="0" :max="15" /></el-form-item>
          <el-form-item label="填空题"><el-input-number v-model="cfg.blank" :min="0" :max="10" /></el-form-item>
          <el-form-item label="简答题"><el-input-number v-model="cfg.short" :min="0" :max="6" /></el-form-item>
          <el-button type="primary" style="width:100%" :disabled="!pptId" :loading="busy" @click="gen"><ZgIcon name="robot" /> AI 生成习题</el-button>
        </el-form>
        <TaskProgress v-if="taskId" :task-id="taskId" @done="onGenDone" />
      </div>

      <div class="zg-card">
        <b>手动加题</b>
        <el-form label-position="top" size="small" style="margin-top:6px">
          <el-form-item label="题型">
            <el-select v-model="nq.q_type" style="width:100%">
              <el-option label="单选" value="single" /><el-option label="多选" value="multi" />
              <el-option label="填空" value="blank" /><el-option label="简答" value="short" />
            </el-select>
          </el-form-item>
          <el-form-item label="题干（支持LaTeX）"><el-input v-model="nq.stem" type="textarea" :rows="2" /></el-form-item>
          <el-form-item v-if="['single','multi'].includes(nq.q_type)" label="选项（每行一个）">
            <el-input v-model="nq.options" type="textarea" :rows="4" placeholder="A. …&#10;B. …" /></el-form-item>
          <el-form-item label="答案"><el-input v-model="nq.answer" placeholder="单选B / 多选ABD / 填空答案 / 简答要点" /></el-form-item>
          <el-form-item label="绑定知识点"><el-input v-model="nq.tag" /></el-form-item>
          <el-button style="width:100%" :disabled="!curQuizId" @click="addQ">加入当前试卷</el-button>
        </el-form>
      </div>
    </el-col>

    <el-col :span="16">
      <div class="zg-card">
        <div class="head">
          <b>试卷列表</b>
          <el-select v-model="curQuizId" size="small" style="width:260px" placeholder="选择试卷编辑">
            <el-option v-for="k in quizzes" :key="k.id" :label="`${k.title}（${k.question_count}题/${k.total_score}分）`" :value="k.id" />
          </el-select>
        </div>
        <el-table :data="quizzes" size="small" @row-click="r => curQuizId = r.id">
          <el-table-column prop="title" label="试卷" show-overflow-tooltip />
          <el-table-column prop="question_count" label="题数" width="60" />
          <el-table-column prop="total_score" label="总分" width="60" />
          <el-table-column prop="class_name" label="班级" width="110" />
          <el-table-column prop="status" label="状态" width="80">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'published' ? 'success' : 'info'">{{ row.status === 'published' ? '已发布' : '草稿' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="attempts" label="作答数" width="70" />
          <el-table-column label="操作" width="70">
            <template #default="{ row }">
              <el-popconfirm :title="row.status === 'published'
                  ? `该试卷已发布，删除后学生将无法作答，作答记录一并删除。确定？`
                  : '删除该试卷及其全部题目？'"
                  @confirm="delQuiz(row.id)">
                <template #reference>
                  <el-button size="small" text type="danger">删除</el-button>
                </template>
              </el-popconfirm>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="quiz" class="zg-card">
        <div class="head">
          <b>{{ quiz.title }} · 题目编辑</b>
          <div>
            <el-select v-model="pubClass" size="small" placeholder="发布班级" style="width:140px">
              <el-option label="计算机2301" value="计算机2301" /><el-option label="计算机2302" value="计算机2302" />
            </el-select>
            <el-button size="small" type="success" @click="publish">发布给班级</el-button>
            <el-button size="small" @click="openExport(`/api/exports/exam/${quiz.id}`)">导出可打印试卷</el-button>
            <el-button size="small" @click="openExport(`/api/exports/exam/${quiz.id}?answers=1`)">导出带答案</el-button>
          </div>
        </div>
        <div v-for="q in quiz.questions" :key="q.id" class="qbox">
          <div class="qhead">
            <el-tag size="small">{{ { single: '单选', multi: '多选', blank: '填空', short: '简答' }[q.q_type] }}</el-tag>
            <el-tag size="small" type="info">{{ q.tag || '无标签' }}</el-tag>
            <span style="font-size: 14px;color:#94a3b8">{{ q.score }}分 · {{ q.source === 'ai' ? 'AI生成' : '手动' }}</span>
            <span style="flex:1"></span>
            <el-button size="small" text type="danger" @click="delQ(q.id)">删除</el-button>
          </div>
          <div class="stem">{{ q.seq }}. {{ q.stem }}</div>
          <div v-if="q.options.length" class="opts">{{ q.options.join('　') }}</div>
          <div class="ans"><ZgIcon name="checkc" /> 答案：{{ q.answer }}</div>
          <div class="exp"><ZgIcon name="bulb" /> 解析：{{ q.explanation }}</div>
        </div>
      </div>
    </el-col>
  </el-row>
  </div>
</template>

<script setup>
import { ref, reactive, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from'element-plus'
import TaskProgress from'@/components/TaskProgress.vue'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import { pptApi, quizApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'
import { saveCtx } from '@/utils/workflow'
import { openExport } from '@/utils/export'

const route = useRoute()
const ppts = ref([]); const quizzes = ref([]); const quiz = ref(null)
const pptId = ref(0); const curQuizId = ref(0); const taskId = ref(0); const busy = ref(false)
const pubClass = ref('计算机2301')
const cfg = reactive({ single: 5, blank: 3, short: 2 })
const nq = reactive({ q_type:'single', stem:'', options:'', answer:'', tag:'' })

onMounted(async () => {
  ppts.value = (await pptApi.list()).filter(p => p.owner_role ==='teacher')
  // 流程条带参进入：直接定位到对应 PPT / 试卷
  const qp = Number(route.query.ppt || 0); if (qp) pptId.value = qp
  const qq = Number(route.query.quiz || route.params.id || 0); if (qq) curQuizId.value = qq
  await reload()
})
async function reload() {
  quizzes.value = await quizApi.list()
  if (curQuizId.value) quiz.value = await quizApi.get(curQuizId.value)
}
watch(curQuizId, async v => { if (v) quiz.value = await quizApi.get(v) })

async function gen() {
  busy.value = true
  try {
    const d = await pptApi.genQuiz(pptId.value, { ...cfg })
    taskId.value = d.task_id
  } finally { busy.value = false }
}
/* 生成完成后自动切到新试卷，并写入备课上下文 */
async function onGenDone(r) {
  taskId.value = 0
  await reload()
  if (r?.quiz_id) {
    curQuizId.value = r.quiz_id
    saveCtx({ quiz: r.quiz_id })
    ElMessage.success(`已生成 ${r.count || ''} 道题，可直接编辑或发布`)
  }
}
async function addQ() {
  await quizApi.addQ(curQuizId.value, {
    q_type: nq.q_type, stem: nq.stem,
    options: nq.options.split('\n').filter(x => x.trim()),
    answer: nq.answer, tag: nq.tag, score: nq.q_type ==='short' ? 10 : 5,
    explanation:'' })
  await reload(); ElMessage.success('已加入试卷')
}
async function delQ(id) { await quizApi.delQ(id); await reload() }
async function delQuiz(id) {
  await quizApi.delQuiz(id)
  if (curQuizId.value === id) { curQuizId.value = 0; quiz.value = null }
  await reload(); ElMessage.success('试卷已删除')
}
async function publish() {
  if (!curQuizId.value) return
  await quizApi.publish(curQuizId.value, { class_name: pubClass.value })
  await reload(); ElMessage.success(`已发布给 ${pubClass.value}`)
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.qbox { border: 1px solid var(--zg-border); border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; }
.qhead { display: flex; gap: 8px; align-items: center; }
.stem { font-weight: 600; margin: 8px 0 4px; }
.opts, .ans, .exp { font-size: 15px; color: #475569; line-height: 1.9; }
.ans { color: #14603f; }
</style>
