<template>
  <!-- 教师仪表盘：Hero 主行动 → 迷你指标 → 图表/待办双列（卡片化，无长文） -->
  <div class="zg-fill-page">
    <div class="zg-hero">
      <div class="hero-txt">
        <span class="hero-badge"><el-icon :size="14"><MagicStick /></el-icon> AI 教学工作台</span>
        <h1>你好，{{ store.user?.display_name || '老师' }}，今天想生成什么课？</h1>
        <p>知识点或授课视频 → 知识框架 → PPT → 讲解视频，全链路一键完成</p>
      </div>
      <div class="hero-actions">
        <el-button size="large" @click="$router.push('/teacher/prepare')">
          <el-icon style="margin-right:6px"><EditPen /></el-icon>开始备课
        </el-button>
        <el-button size="large" class="is-ghost" @click="$router.push('/teacher/video-parse')">
          <el-icon style="margin-right:6px"><Upload /></el-icon>解析授课视频
        </el-button>
      </div>
    </div>

    <!-- 核心产出指标（加载态用骨架屏，避免数字从 0 跳到真实值） -->
    <div v-if="!loaded" class="zg-metrics">
      <div v-for="i in 6" :key="i" class="zg-metric">
        <el-skeleton :rows="1" animated style="width:100%" />
      </div>
    </div>
    <div v-else class="zg-metrics">
      <div class="zg-metric"><span class="mi"><ZgIcon name="chart" /></span><div><div class="mn">{{ c.ppt_count }}</div><div class="ml">已生成 PPT</div></div></div>
      <div class="zg-metric"><span class="mi"><ZgIcon name="film" /></span><div><div class="mn">{{ c.lecture_count }}</div><div class="ml">讲解视频</div></div></div>
      <div class="zg-metric"><span class="mi"><ZgIcon name="layers" /></span><div><div class="mn">{{ c.outline_count }}</div><div class="ml">结构化大纲</div></div></div>
      <div class="zg-metric"><span class="mi"><ZgIcon name="users" /></span><div><div class="mn">{{ c.students }}</div><div class="ml">班级学生</div></div></div>
      <div class="zg-metric"><span class="mi"><ZgIcon name="memo" /></span><div><div class="mn">{{ c.attempts }}</div><div class="ml">累计作答</div></div></div>
      <div class="zg-metric">
        <span class="mi" :style="{ background: rateColor.soft, color: rateColor.main }"><ZgIcon name="target" /></span>
        <div><div class="mn" :style="{ color: rateColor.main }">{{ Math.round((c.avg_correct_rate || 0) * 100) }}%</div><div class="ml">班级平均正确率</div></div>
      </div>
    </div>

    <!-- 功能入口（图标行动卡）-->
    <div class="sec-title">功能入口</div>
    <div class="zg-actions">
      <div class="zg-action" @click="$router.push('/teacher/ppt-generate')">
        <span class="ai-ico"><el-icon><Document /></el-icon></span>
        <div class="ai-body"><div class="ai-title">PPT生成<span class="arrow">→</span></div>
          <div class="ai-desc">按知识点一键生成课件，无PPT知识点优先</div></div>
      </div>
      <div class="zg-action" @click="$router.push('/teacher/prepare')">
        <span class="ai-ico"><el-icon><EditPen /></el-icon></span>
        <div class="ai-body"><div class="ai-title">知识点备课<span class="arrow">→</span></div>
          <div class="ai-desc">文本 / 文档 / 手写 → AI 知识框架 → PPT</div></div>
      </div>
      <div class="zg-action" @click="$router.push('/teacher/video-parse')">
        <span class="ai-ico"><el-icon><VideoCamera /></el-icon></span>
        <div class="ai-body"><div class="ai-title">授课视频解析<span class="arrow">→</span></div>
          <div class="ai-desc">转写 + 语义分段，旧课快速结构化</div></div>
      </div>
      <div class="zg-action" @click="$router.push('/teacher/lecture')">
        <span class="ai-ico"><el-icon><Film /></el-icon></span>
        <div class="ai-body"><div class="ai-title">视频生成中心<span class="arrow">→</span></div>
          <div class="ai-desc">片段缓存增量合成，改一页只渲一页</div></div>
      </div>
      <div class="zg-action" @click="$router.push('/teacher/quiz')">
        <span class="ai-ico"><el-icon><Checked /></el-icon></span>
        <div class="ai-body"><div class="ai-title">习题管理与批改<span class="arrow">→</span></div>
          <div class="ai-desc">AI 出题 · 客观自动批 · 主观 AI 评分</div></div>
      </div>
      <div class="zg-action" @click="$router.push('/teacher/board')">
        <span class="ai-ico"><el-icon><DataAnalysis /></el-icon></span>
        <div class="ai-body"><div class="ai-title">班级学情看板<span class="arrow">→</span></div>
          <div class="ai-desc">薄弱热力图 · 错题下钻 · 费曼作品点评</div></div>
      </div>
      <div class="zg-action" @click="$router.push('/resources')">
        <span class="ai-ico"><el-icon><FolderOpened /></el-icon></span>
        <div class="ai-body"><div class="ai-title">资源素材库<span class="arrow">→</span></div>
          <div class="ai-desc">全部产物按学科 / 知识点 / 类型检索</div></div>
      </div>
    </div>

    <el-row class="zg-fill-panels" :gutter="16" style="margin-top:20px">
      <el-col :xs="24" :sm="24" :md="14">
        <div class="zg-card">
          <div class="head"><b>知识点分布</b><span class="sub">按 PPT 页面标签统计</span></div>
          <el-skeleton v-if="!loaded" :rows="5" animated class="zg-skeleton" style="margin-top:12px" />
          <div v-show="loaded" ref="barEl" style="height:276px;margin-top:6px"></div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="24" :md="10">
        <div class="zg-card">
          <div class="head">
            <b>待点评费曼作品</b>
            <el-tag v-if="c.pending_works" type="warning" effect="light" round>{{ c.pending_works }} 份待审</el-tag>
          </div>
          <el-table :data="works" size="small" max-height="250" style="margin-top:10px" @row-click="openReview">
            <el-table-column prop="student" label="学生" width="86" />
            <el-table-column prop="title" label="作品" show-overflow-tooltip />
            <el-table-column prop="review_status" label="状态" width="82">
              <template #default="{ row }">
                <el-tag size="small" round :type="row.review_status === 'pending' ? 'warning' : 'success'">
                  {{ row.review_status === 'pending' ? '待点评' : '已点评' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="76" align="center">
              <template #default="{ row }">
                <el-button size="small" text type="primary" @click.stop="openReview(row)">点评</el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="!works.length" description="暂无学生提交作品" :image-size="54" />
        </div>
      </el-col>
    </el-row>

    <!-- 片段缓存效能：一行 chips，不抢视觉 -->
    <div class="cache-line">
      <span class="cl-label"><el-icon :size="15"><Cpu /></el-icon> 视频渲染缓存效能</span>
      <div class="zg-chips">
        <span class="zg-chip"><span class="dot"></span>复用率 <b>{{ cache.hit_rate != null ? (cache.hit_rate * 100).toFixed(0) + '%' : '—' }}</b></span>
        <span class="zg-chip">节省渲染 <b>{{ cache.saved_ms != null ? (cache.saved_ms / 60000).toFixed(1) + ' min' : '—' }}</b></span>
        <span class="zg-chip">跨课程复用 <b>{{ cache.cross_course_reuses ?? '—' }}</b> 次</span>
        <span class="zg-chip">缓存片段 <b>{{ cache.segment_count ?? '—' }}</b> 个</span>
      </div>
    </div>
    <WorkReviewDialog v-model="reviewDlg" :work="reviewWork" @saved="onWorkSaved" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useRouter } from'vue-router'
import * as echarts from'echarts'
import { statsApi, workApi, lessonApi } from'@/api'
import { useUserStore } from'@/stores/user'
import { themeVars } from '@/utils/theme'
import ZgIcon from '@/components/ZgIcon.vue'
import WorkReviewDialog from '@/components/WorkReviewDialog.vue'

const router = useRouter()
const store = useUserStore()
const c = ref({}); const works = ref([]); const barEl = ref(null)
const reviewDlg = ref(false), reviewWork = ref(null)
const cache = ref({})
const loaded = ref(false)
let chart = null

const rateColor = computed(() => {
  const r = c.value.avg_correct_rate || 0
  return r >= 0.75 ? { main:'#0d9488', soft:'#e6faf7' }
       : r >= 0.5 ? { main:'#d97706', soft:'#fdf4e7' }
       : { main:'#dc2626', soft:'#fdeaea' }
})

onMounted(async () => {
  const [s, w, g] = await Promise.all([statsApi.teacher(), workApi.list(),
    lessonApi.cacheStats().catch(() => ({}))])
  c.value = s.cards; works.value = w.filter(x => x.lecture_status ==='ready').slice(0, 6)
  cache.value = g || {}
  loaded.value = true
  nextTick(() => drawChart(s))
  window.addEventListener('resize', resizeChart)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeChart)
  chart?.dispose(); chart = null
})

function resizeChart() { chart?.resize() }

/* 图表配色读取当前 [data-role] 主题变量，随角色自动切换 */
function drawChart(s) {
  if (!barEl.value) return
  const v = themeVars()
  chart?.dispose()
  chart = echarts.init(barEl.value)
  chart.setOption({
    grid: { left: 96, right: 28, top: 12, bottom: 20 },
    xAxis: { type:'value', axisLabel: { fontSize: 12.5, color: v.textSub },
             splitLine: { lineStyle: { color: v.border } } },
    yAxis: { type:'category', data: s.tag_dist.map(t => t.name).reverse(),
            axisLabel: { fontSize: 13, color:'#475569' }, axisTick: { show: false },
            axisLine: { show: false } },
    tooltip: { trigger:'axis', axisPointer: { type:'shadow' },
               backgroundColor:'rgba(15,23,42,.92)', borderWidth: 0,
               textStyle: { color:'#f8fafc', fontSize: 13 } },
    series: [{ type:'bar', barWidth: 13,
               data: s.tag_dist.map(t => t.value).reverse(),
               itemStyle: { borderRadius: [0, 7, 7, 0],
                 color: new echarts.graphic.LinearGradient(0, 0, 1, 0,
                   [{ offset: 0, color: v.chart2 }, { offset: 1, color: v.chart1 }]) },
               label: { show: true, position:'right', fontSize: 12.5, color:'#64748b' },
               animationDuration: 520, animationEasing: 'cubicOut' }]
  })
}
function viewWork(w) { if (w.lecture_id) router.push(`/student/learn/${w.lecture_id}`) }
function openReview(w) {
  if (!w?.id) return
  reviewWork.value = w
  reviewDlg.value = true
}
function onWorkSaved(r) {
  const row = works.value.find(x => x.id === r.id)
  if (row) {
    row.review_status = 'reviewed'
    row.teacher_comment = r.teacher_comment
    row.annotations = r.annotations
  }
  c.value.pending_works = Math.max(0, (c.value.pending_works || 1) - 1)
}
</script>

<style scoped>
.sec-title { font-size: 15px; font-weight: 700; color: var(--zg-text-sub);
  margin: 22px 0 12px; letter-spacing: .5px; }
.cache-line { margin-top: 20px; display: flex; align-items: center; gap: 18px; flex-wrap: wrap;
  background: var(--zg-card); border: 1px solid var(--zg-border); border-radius: 14px;
  padding: 14px 20px; box-shadow: var(--zg-shadow); }
.cl-label { display: flex; align-items: center; gap: 7px; font-size: 14.5px;
  font-weight: 700; color: var(--zg-text); flex-shrink: 0; }
:deep(.el-table__row) { cursor: pointer; }
</style>
