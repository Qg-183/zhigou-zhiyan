<template>
  <!-- 页面11 习题作答页：答题卡布局 + 计时 + 提交即时反馈对错解析 -->
  <div v-if="quiz">
    <div class="head">
      <b>{{ quiz.title }}（{{ quiz.total_score }}分）</b>
      <div>
        <el-tag>用时 {{ fmt(elapsed) }}</el-tag>
        <el-button type="primary" :loading="busy" @click="submit">提交答卷</el-button>
      </div>
    </div>

    <el-row :gutter="14">
      <el-col :span="17">
        <div v-for="(q, i) in quiz.questions" :key="q.id" class="zg-card q" :ref="el => qEls[i] = el">
          <div class="qh">
            <el-tag size="small" :type="q.q_type === 'short' ? 'warning' : ''">{{ qType[q.q_type] }}</el-tag>
            <span>第 {{ i + 1 }} 题（{{ q.score }}分）</span>
            <el-tag v-if="q.tag" size="small" type="info">{{ q.tag }}</el-tag>
            <el-tag v-if="result && result.items[i]" size="small" :type="result.items[i].is_correct ? 'success' : 'danger'" style="margin-left:auto">
              <template v-if="result.items[i].is_correct"><ZgIcon name="check" /> 正确</template>
              <template v-else><ZgIcon name="cross" /> 错误</template>
              {{ result.items[i].score }}/{{ q.score }}分
            </el-tag>
          </div>
          <div class="stem">{{ q.stem }}</div>

          <template v-if="!result">
            <el-radio-group v-if="q.q_type === 'single'" v-model="answers[q.id]" class="optg">
              <el-radio v-for="o in q.options" :key="o" :value="optKey(o)">{{ o }}</el-radio>
            </el-radio-group>
            <el-checkbox-group v-else-if="q.q_type === 'multi'" v-model="multi[q.id]" class="optg">
              <el-checkbox v-for="o in q.options" :key="o" :value="optKey(o)">{{ o }}</el-checkbox>
            </el-checkbox-group>
            <el-input v-else-if="q.q_type === 'blank'" v-model="answers[q.id]" placeholder="多个空用 | 分隔" />
            <el-input v-else v-model="answers[q.id]" type="textarea" :rows="4" placeholder="写下你的解答（AI评分）" />
          </template>

          <div v-else class="fb">
            <p><b><ZgIcon name="checkc" /> 正确答案：</b>{{ q.answer }}</p>
            <p v-if="q.explanation"><b><ZgIcon name="bulb" /> 解析：</b>{{ q.explanation }}</p>
            <p v-if="result.items[i].user_answer !== undefined"><b>你的答案：</b>{{ result.items[i].user_answer || '（未作答）' }}</p>
            <p v-if="result.items[i].ai_feedback" class="ai"><b><ZgIcon name="robot" /> AI点评：</b>{{ result.items[i].ai_feedback }}</p>
          </div>
        </div>
      </el-col>

      <!-- 答题卡 -->
      <el-col :span="7">
        <div class="zg-card card-box">
          <b>答题卡</b>
          <div class="grid">
            <div v-for="(q, i) in quiz.questions" :key="q.id" class="cell"
                 :class="{ done: isDone(q), cur: curIdx === i, wrong: result && !result.items[i]?.is_correct }"
                 @click="qEls[i]?.scrollIntoView({ behavior: 'smooth' })">{{ i + 1 }}</div>
          </div>
          <p style="font-size: 14px;color:#94a3b8">已作答 {{ answered }}/{{ quiz.questions.length }}</p>
          <div v-if="result" class="score">
            <div class="big">{{ result.total_score }}</div>
            <div>总分 {{ quiz.total_score }}</div>
            <el-button v-if="result.need_ai_grading" size="small" @click="checkGrade">简答题AI批改中，点此刷新</el-button>
            <el-button v-else size="small" type="primary" @click="$router.push('/student/weakness')">查看薄弱清单 →</el-button>
          </div>
        </div>

        <!-- 提交后的下一步推荐（把闭环继续往下推，而不是停在分数上） -->
        <div v-if="result" class="zg-card next-card">
          <b>下一步推荐</b>
          <div class="nx" @click="$router.push('/student/weakness')">
            <span class="nx-i">1</span>
            <div><div class="nx-t">去薄弱清单巩固</div>
              <div class="nx-d">{{ wrongCount ? `${wrongCount} 道错题已自动归档` : '本次全对，去挑几个薄弱点加强' }}</div></div>
            <span class="nx-a">→</span>
          </div>
          <div class="nx" @click="askAiWrong">
            <span class="nx-i">2</span>
            <div><div class="nx-t">让 AI 换个角度讲错题</div>
              <div class="nx-d">自动带上题干与知识点标签提问</div></div>
            <span class="nx-a">→</span>
          </div>
          <div v-if="lectureId" class="nx" @click="$router.push(`/student/learn/${lectureId}`)">
            <span class="nx-i">3</span>
            <div><div class="nx-t">回看配套讲解视频</div>
              <div class="nx-d">把没掌握的那一页再看一遍</div></div>
            <span class="nx-a">→</span>
          </div>
          <div v-else class="nx" @click="$router.push('/student/graph')">
            <span class="nx-i">3</span>
            <div><div class="nx-t">去知识图谱看前后联系</div>
              <div class="nx-d">定位该知识点的先修与后继</div></div>
            <span class="nx-a">→</span>
          </div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute } from'vue-router'
import { ElMessage, ElMessageBox } from'element-plus'
import { quizApi, lectureApi } from'@/api'
import { setAiContext } from '@/utils/aiContext'
import ZgIcon from '@/components/ZgIcon.vue'

const route = useRoute()
const quiz = ref(null); const attemptId = ref(0)
const answers = reactive({}); const multi = reactive({})
const qEls = ref([]); const curIdx = ref(0)
const result = ref(null); const busy = ref(false)
const elapsed = ref(0); let clock = null
const qStart = {}
const qType = { single:'单选', multi:'多选', blank:'填空', short:'简答' }
const lectureId = ref(0)
const wrongCount = computed(() =>
  result.value ? (result.value.items || []).filter(i => !i.is_correct).length : 0)

/* 把"当前试卷/当前题/知识点标签"同步给 AI 助手 */
function syncAi() {
  const q = quiz.value?.questions?.[curIdx.value]
  setAiContext({ path: route.path, title: quiz.value?.title || '习题作答',
    detail: q ? `学生正在做第 ${curIdx.value + 1} 题（共 ${quiz.value.questions.length} 题），题干：${String(q.stem).slice(0, 120)}；知识点标签：${q.tag || '未标注'}`
              : '学生正在作答' })
}
watch(curIdx, syncAi)

function askAiWrong() {
  const items = result.value?.items || []
  const first = items.find(i => !i.is_correct)
  const q = quiz.value.questions.find(x => x.id === first?.question_id)
  if (!q) return ElMessage.info('本次没有错题，去薄弱清单挑几道变式练习吧')
  const text = `我在试卷「${quiz.value.title}」里做错了这道题：${q.stem}（知识点：${q.tag || '未标注'}）。请用「结论-解析-例子」讲讲我该怎么做。`
  window.dispatchEvent(new CustomEvent('zg-ai-ask', { detail: { q: text } }))
}

onMounted(async () => {
  const d = await quizApi.start(route.params.qid)
  quiz.value = d; attemptId.value = d.attempt_id
  d.questions.forEach(q => { if (q.q_type ==='multi') multi[q.id] = [] })
  clock = setInterval(() => { elapsed.value++ }, 1000)
  // 记录每题聚焦时间 → 作答时长
  document.addEventListener('focusin', onFocus)
  syncAi()
  // 找配套讲解视频（用于"回看视频"引导）
  try {
    const all = await quizApi.list()
    const meta = all.find(k => k.id === +route.params.qid)
    if (meta?.ppt_id) {
      const ls = await lectureApi.list()
      lectureId.value = (ls.find(l => l.ppt_id === meta.ppt_id) || {}).id || 0
    }
  } catch { /* 无配套视频不阻塞答题 */ }
})
onBeforeUnmount(() => { clearInterval(clock); document.removeEventListener('focusin', onFocus) })

function onFocus(e) {
  const el = e.target.closest?.('.q')
  const i = qEls.value?.indexOf(el)
  if (i >= 0) { qStart[i] = Date.now(); curIdx.value = i }
}
function optKey(o) { return (o.trim()[0] ||'').toUpperCase() }
function isDone(q) { return q.q_type ==='multi' ? (multi[q.id] || []).length : !!answers[q.id] }
const answered = computed(() => quiz.value?.questions.filter(isDone).length || 0)
const fmt = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2,'0')}`

async function submit() {
  await ElMessageBox.confirm(`已作答 ${answered.value}/${quiz.value.questions.length} 题，确定提交？`,'提交确认')
  busy.value = true
  try {
    const items = quiz.value.questions.map((q, i) => {
      let ans = q.q_type ==='multi' ? (multi[q.id] || []).sort().join('') : (answers[q.id] ||'')
      return { question_id: q.id, answer: ans,
               duration_sec: qStart[i] ? Math.round((Date.now() - qStart[i]) / 1000) : Math.min(elapsed.value, 600) }
    })
    result.value = await quizApi.submit(attemptId.value, { items })
    // 回填答案供展示
    quiz.value.questions.forEach((q, i) => {
      const it = result.value.items.find(x => x.question_id === q.id)
      if (it) it.user_answer = it.user_answer
    })
    result.value.items.forEach(it => { const q = quiz.value.questions.find(x => x.id === it.question_id); it.user_answer = it.user_answer })
    ElMessage.success(result.value.need_ai_grading ?'已提交！客观题即时批改，简答题AI评分中' :'批改完成！')
  } finally { busy.value = false }
}

async function checkGrade() {
  const d = await quizApi.attempt(attemptId.value)
  result.value = d
  if (d.need_ai_grading) ElMessage.info('简答题仍在批改中，请稍后再刷新')
  else ElMessage.success('批改完成，结果已更新')
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; font-size: 17px; }
.q .qh { display: flex; gap: 8px; align-items: center; font-size: 14.5px; color: #64748b; }
.stem { font-weight: 600; margin: 10px 0; line-height: 1.7; }
/* 选项：紧跟题干左对齐，整行可点，选中态高亮 */
.optg { display: flex; flex-direction: column; align-items: stretch; gap: 8px; width: 100%; }
.optg :deep(.el-radio), .optg :deep(.el-checkbox) {
  width: 100%; max-width: 640px; margin: 0; padding: 10px 14px;
  border: 1px solid var(--zg-border); border-radius: 10px; background: #fff;
  height: auto; transition: .15s; align-items: center; }
.optg :deep(.el-radio:hover), .optg :deep(.el-checkbox:hover) { border-color: var(--zg-primary-2); background: var(--zg-primary-soft); }
.optg :deep(.el-radio.is-checked), .optg :deep(.el-checkbox.is-checked) {
  border-color: var(--zg-primary); background: var(--zg-primary-soft); }
.optg :deep(.el-radio__label), .optg :deep(.el-checkbox__label) { font-size: 15px; color: #33415c; white-space: normal; line-height: 1.6; }
.optg :deep(.el-input) { max-width: 640px; }
.fb { background: #f5f8ff; border-radius: 8px; padding: 12px 16px; font-size: 15px; }
.fb p { margin: 4px 0; color: #475569; }
.fb .ai { color: #7c3aed; }
.card-box { position: sticky; top: 10px; }
.grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; margin: 12px 0; }
.cell { height: 34px; border-radius: 8px; background: #eef2fa; display: flex; align-items: center;
        justify-content: center; cursor: pointer; font-size: 14.5px; color: #475569; }
.cell.done { background: var(--zg-primary); color: #fff; }
.cell.cur { outline: 2px solid #f59e0b; }
.cell.wrong { background: #ef4444; color: #fff; }
.score { text-align: center; border-top: 1px dashed var(--zg-border); padding-top: 12px; }
.score .big { font-size: 40px; font-weight: 800; color: var(--zg-primary); }
/* 下一步推荐 */
.next-card { margin-top: 12px; }
.nx { display: flex; align-items: center; gap: 10px; padding: 9px 10px; margin-top: 8px;
  border: 1px solid var(--zg-border); border-radius: 10px; cursor: pointer; transition: .15s; }
.nx:hover { border-color: var(--zg-primary-2); background: var(--zg-primary-soft); }
.nx-i { width: 22px; height: 22px; border-radius: 50%; background: var(--zg-primary-soft);
  color: var(--zg-primary); font-size: 12px; font-weight: 800; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center; }
.nx > div { min-width: 0; flex: 1; }
.nx-t { font-size: 14px; font-weight: 600; color: var(--zg-text); }
.nx-d { font-size: 12.5px; color: var(--zg-text-sub); margin-top: 1px; }
.nx-a { color: #cbd5e1; }
</style>
