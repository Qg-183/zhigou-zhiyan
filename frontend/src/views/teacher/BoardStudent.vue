<template>
  <!-- 班级看板 · 学生详情（新窗口打开，返回按钮回到看板页） -->
  <div class="page" v-loading="loading">
    <div class="head">
      <el-button text class="back" @click="goBack">
        <el-icon><ArrowLeft /></el-icon>返回看板
      </el-button>
      <div v-if="d.student" class="who">
        <span class="av" :style="{ background: avColor }">{{ (d.student.name || '?').slice(0, 1) }}</span>
        <b>{{ d.student.name }}</b>
        <el-tag size="small" effect="plain" round>{{ d.student.class_name }}</el-tag>
        <template v-if="summary">
          <span class="kv" v-if="summary.correct_rate != null">正确率 <b :style="{ color: accColor(summary.correct_rate) }">{{ Math.round(summary.correct_rate * 100) }}%</b></span>
          <span class="kv">作答 <b>{{ summary.attempts }}次</b></span>
          <span class="kv" v-if="summary.avg_score != null">平均分 <b>{{ summary.avg_score }}</b></span>
        </template>
      </div>
    </div>

    <div class="cols" v-if="d.student">
      <!-- 左：作答记录 -->
      <div class="col zg-card">
        <h4>作答记录（{{ d.attempts.length }} 次）</h4>
        <el-empty v-if="!d.attempts.length" description="还没有作答记录" :image-size="50" />
        <div v-for="a in d.attempts" :key="a.id" class="att">
          <div class="att-h">
            <b>{{ a.quiz }}</b>
            <span class="score">{{ a.score }} 分 · 对{{ a.correct }}/共{{ a.total }}</span>
            <small>{{ a.started_at }}</small>
          </div>
          <div v-if="a.wrong_tags.length" class="tags">
            错点：<el-tag v-for="t in a.wrong_tags" :key="t" size="small" type="danger" effect="plain">{{ t }}</el-tag>
          </div>
        </div>
      </div>

      <!-- 右：知识点总览 + 薄弱点 + 作品 -->
      <div class="col zg-card">
        <el-tabs v-model="tab">
          <el-tab-pane :label="`知识点总览（${kpSummary.total}）`" name="kp">
            <div class="kp-sum">
              <el-tag size="small" type="danger" effect="plain">薄弱 {{ kpSummary.weak }}</el-tag>
              <el-tag size="small" type="warning" effect="plain">巩固中 {{ kpSummary.improving }}</el-tag>
              <el-tag size="small" type="success" effect="plain">已掌握 {{ kpSummary.mastered }}</el-tag>
              <el-tag size="small" type="info" effect="plain">未测评 {{ kpSummary.untested }}</el-tag>
            </div>
            <el-empty v-if="!d.knowledge_points?.length" description="暂无知识点数据" :image-size="40" />
            <div class="kp-list">
              <div v-for="k in d.knowledge_points" :key="k.tag_id" class="kp-row">
                <span class="kname" :title="k.name">{{ k.name }}</span>
                <span class="ksub">{{ k.subject }}</span>
                <el-tag size="small" effect="plain">{{ lvName(k.level) }}</el-tag>
                <div class="ktheta">
                  <el-progress v-if="k.theta != null" :percentage="Math.round(k.theta * 100)"
                               :stroke-width="8" :color="accColor(k.theta)" style="width:110px" />
                  <span v-else class="none">—</span>
                </div>
                <el-tag size="small" :type="stateType(k.state)" effect="plain">{{ stateText(k.state) }}</el-tag>
                <small class="kerr">错{{ k.errors }}次</small>
                <el-button v-if="!k.pages" size="small" type="warning" plain
                           @click="$router.push(`/teacher/ppt-generate?tag_id=${k.tag_id}`)">生成PPT</el-button>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane :label="`薄弱知识点（${d.weakness.length}）`" name="weak">
            <el-empty v-if="!d.weakness.length" description="暂无薄弱记录" :image-size="40" />
            <div v-for="w in d.weakness" :key="w.tag" class="wk">
              <span class="wkt">{{ w.tag }}</span>
              <el-progress :percentage="Math.round(w.theta * 100)" :stroke-width="8" style="width:150px"
                           :color="accColor(w.theta)" />
              <small>错{{ w.errors }}次</small>
            </div>
          </el-tab-pane>

          <el-tab-pane :label="`费曼作品（${d.works.length}）`" name="works">
            <el-empty v-if="!d.works.length" description="还没有提交作品" :image-size="40" />
            <div v-for="w in d.works" :key="w.id" class="wk">
              <span class="wkt">{{ w.title }}</span>
              <el-tag size="small" :type="w.has_video ? 'success' : 'info'">{{ w.has_video ? '有视频' : '仅PPT' }}</el-tag>
              <el-tag v-if="w.reviewed" size="small">已点评</el-tag>
              <small>{{ w.created_at }}</small>
              <el-button size="small" text type="primary" @click="openReview(w)">点评</el-button>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>

    <WorkReviewDialog v-model="reviewDlg" :work="reviewWork" @saved="onWorkSaved" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { statsApi } from '@/api'
import WorkReviewDialog from '@/components/WorkReviewDialog.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const d = ref({})
const summary = ref(null)
const reviewDlg = ref(false), reviewWork = ref(null)
const tab = ref('kp')

const kpSummary = computed(() => d.value.kp_summary || {
  total: d.value.knowledge_points?.length || 0,
  weak: 0, improving: 0, mastered: 0, untested: 0
})
const lvName = l => ({ remember: '识记', understand: '理解', apply: '应用', analyze: '分析' }[l] || '未分级')
const stateType = s => ({ weak: 'danger', improving: 'warning', mastered: 'success' }[s] || 'info')
const stateText = s => ({ weak: '薄弱', improving: '巩固中', mastered: '已掌握', untested: '未测评' }[s] || s)

const accColor = a => a >= 0.75 ? '#22c55e' : a >= 0.5 ? '#f59e0b' : '#ef4444'
const avColor = computed(() => {
  const a = summary.value?.correct_rate
  if (a == null) return '#94a3b8'
  return a >= 0.75 ? '#16a34a' : a >= 0.5 ? '#d97706' : '#dc2626'
})

function goBack() {
  router.push('/teacher/board')
}

onMounted(async () => {
  loading.value = true
  try {
    d.value = await statsApi.boardStudent(route.params.id)
    const board = await statsApi.classBoard()
    summary.value = board.students.find(s => s.id === +route.params.id) || null
  } finally { loading.value = false }
})

function openReview(w) {
  if (!w?.id) return
  reviewWork.value = { ...w, student: summary.value?.name || d.value?.student?.name || '' }
  reviewDlg.value = true
}
function onWorkSaved(r) {
  const row = (d.value.works || []).find(x => x.id === r.id)
  if (row) {
    row.reviewed = true
    row.review_status = 'reviewed'
    row.teacher_comment = r.teacher_comment
    row.annotations = r.annotations
  }
}
</script>

<style scoped>
.page { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.head { display: flex; align-items: center; gap: 14px; margin-bottom: 10px; }
.back { flex: none; }
.who { display: flex; align-items: center; gap: 10px; }
.who b { font-size: 17px; color: #1e293b; }
.av {
  width: 36px; height: 36px; border-radius: 50%; color: #fff; flex: none;
  display: flex; align-items: center; justify-content: center; font-size: 16px; font-weight: 600;
}
.kv { font-size: 13.5px; color: #64748b; }
.kv b { color: var(--zg-primary); }

.cols { flex: 1; min-height: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.col { overflow-y: auto; min-height: 0; }
h4 { margin: 2px 0 10px; font-size: 14.5px; color: var(--zg-primary); }
.att { background: #f5f8ff; border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; }
.att-h { display: flex; align-items: baseline; gap: 10px; font-size: 14px; }
.att-h .score { color: var(--zg-primary); font-weight: 600; }
.att-h small { color: #94a3b8; margin-left: auto; }
.tags { margin-top: 5px; font-size: 13px; color: #64748b; }
.tags .el-tag { margin-right: 5px; }
.wk { display: flex; align-items: center; gap: 10px; padding: 7px 0; font-size: 14px; color: #33415c; border-bottom: 1px dashed var(--zg-border); }
.wkt { width: 140px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.wk small { color: #94a3b8; margin-left: auto; }

.kp-sum { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.kp-list { max-height: calc(100vh - 280px); overflow-y: auto; }
.kp-row {
  display: flex; align-items: center; gap: 8px; padding: 7px 2px;
  border-bottom: 1px dashed var(--zg-border); font-size: 13.5px;
}
.kname { width: 132px; flex: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-weight: 600; color: #33415c; }
.ksub { width: 52px; flex: none; font-size: 12px; color: #94a3b8; }
.ktheta { width: 118px; flex: none; }
.kerr { margin-left: auto; color: #94a3b8; }
.none { color: #cbd5e1; }
</style>
