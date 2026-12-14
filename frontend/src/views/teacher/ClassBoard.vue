<template>
  <!-- 班级学情看板：一横条一名学生，可点击查看详情（新窗口）；班级筛选 + 学生搜索 + 分页 -->
  <div class="page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">班级学情看板</h2>
        <p class="zg-page-sub">每一条代表一名学生 · 点击横条查看该学生学习详情</p>
      </div>
      <div class="filters">
        <el-select v-model="cls" placeholder="全部班级" clearable size="default" style="width:150px"
                   @change="onFilter">
          <el-option v-for="c in classes" :key="c" :label="c" :value="c" />
        </el-select>
        <el-input v-model="kw" placeholder="搜索学生姓名" clearable size="default" style="width:200px"
                  @input="onFilter" @clear="onFilter">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button size="default" @click="openExport(`/api/exports/class-board${cls ? '?class=' + encodeURIComponent(cls) : ''}`)">
          导出学情看板 / PDF
        </el-button>
      </div>
    </div>

    <!-- 学生横条列表（内部滚动，页面不整体下滑） -->
    <div class="rows zg-card" v-loading="loading && all.length > 0">
      <el-skeleton v-if="loading && !all.length" :rows="8" animated class="zg-skeleton" />
      <template v-else>
      <div v-for="(s, i) in pageRows" :key="s.id" class="srow" @click="openDetail(s)">
        <span class="no">{{ (page - 1) * SIZE + i + 1 }}</span>
        <span class="av" :style="{ background: avColor(s.correct_rate) }">{{ (s.name || '?').slice(0, 1) }}</span>
        <div class="who">
          <b class="nm">{{ s.name }}</b>
          <el-tag size="small" effect="plain" round>{{ s.class_name }}</el-tag>
        </div>
        <div class="metric">
          <small>作答</small><b>{{ s.attempts }}次</b>
        </div>
        <div class="metric acc">
          <small>平均正确率</small>
          <el-progress v-if="s.correct_rate != null" :percentage="Math.round(s.correct_rate * 100)"
                       :stroke-width="9" :color="accColor(s.correct_rate)" style="width:130px" />
          <b v-else class="none">—</b>
        </div>
        <div class="metric">
          <small>平均分</small><b>{{ s.avg_score ?? '—' }}</b>
        </div>
        <div class="metric">
          <small>薄弱点</small><b :class="{ warn: s.weak_count > 0 }">{{ s.weak_count }}</b>
        </div>
        <div class="metric kp">
          <small>已掌握知识点</small><b>{{ s.kp_mastered ?? 0 }}/{{ s.kp_total ?? 0 }}</b>
        </div>
        <div class="metric">
          <small>作品</small><b>{{ s.works }}</b>
        </div>
        <div class="tags">
          <el-tag v-for="w in s.weak_tags" :key="w.tag" size="small" type="danger" effect="plain"
                  style="cursor:pointer" @click.stop="$router.push({ path: '/teacher/ppt-generate', query: { name: w.tag } })">
            {{ w.tag }} ×{{ w.errors }}
          </el-tag>
        </div>
        <span class="go">详情 <el-icon><ArrowRight /></el-icon></span>
      </div>
      <el-empty v-if="!loading && !pageRows.length" description="暂无符合条件的学生" :image-size="70" />
      </template>
    </div>

    <!-- 分页条 -->
    <div class="pager">
      <span class="sum">共 {{ rows.length }} 名学生 · 每页 {{ SIZE }} 名 · 共 {{ totalPage }} 页</span>
      <div class="ctrl">
        <el-button size="small" :disabled="page <= 1" @click="go(page - 1)">
          <el-icon><ArrowLeft /></el-icon>上一页</el-button>
        <span class="cur">{{ page }} / {{ totalPage }}</span>
        <el-button size="small" :disabled="page >= totalPage" @click="go(page + 1)">
          下一页<el-icon><ArrowRight /></el-icon></el-button>
        <span class="jump">跳至</span>
        <el-input v-model="jump" size="small" style="width:56px" @keyup.enter="doJump" />
        <el-button size="small" @click="doJump">页</el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { statsApi } from '@/api'
import { openSingleWindow } from '@/utils/singleWindow'
import { openExport } from '@/utils/export'

const SIZE = 10
const router = useRouter()
const loading = ref(false)
const all = ref([])
const classes = ref([])
const cls = ref('')
const kw = ref('')
const page = ref(1)
const jump = ref('')

const rows = computed(() => {
  const k = kw.value.trim()
  return all.value.filter(s =>
    (!cls.value || s.class_name === cls.value) &&
    (!k || (s.name || '').includes(k)))
})
const totalPage = computed(() => Math.max(1, Math.ceil(rows.value.length / SIZE)))
const pageRows = computed(() =>
  rows.value.slice((page.value - 1) * SIZE, page.value * SIZE))

const accColor = a => a >= 0.75 ? '#22c55e' : a >= 0.5 ? '#f59e0b' : '#ef4444'
const avColor = a => a == null ? '#94a3b8' : a >= 0.75 ? '#16a34a' : a >= 0.5 ? '#d97706' : '#dc2626'

async function load() {
  loading.value = true
  try {
    const d = await statsApi.classBoard()
    all.value = d.students
    classes.value = d.classes
  } finally { loading.value = false }
}
onMounted(load)

function onFilter() { page.value = 1 }
function go(p) {
  page.value = Math.min(Math.max(1, p), totalPage.value)
}
function doJump() {
  const n = parseInt(jump.value, 10)
  if (!n || n < 1 || n > totalPage.value) {
    jump.value = ''
    return
  }
  page.value = n
  jump.value = ''
}
function openDetail(s) {
  openSingleWindow(router.resolve(`/teacher/board/student/${s.id}?from=board`).href)
}
</script>

<style scoped>
.page { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px; }
.filters { display: flex; gap: 10px; }

.rows { flex: 1; min-height: 0; overflow-y: auto; padding: 8px; }
.srow {
  display: flex; align-items: center; gap: 12px;
  padding: 10px 12px; border-radius: 12px; cursor: pointer;
  border: 1px solid transparent;
  transition: background var(--zg-dur, .15s) var(--zg-ease, ease), border-color var(--zg-dur, .15s) var(--zg-ease, ease), transform var(--zg-dur, .15s) var(--zg-ease, ease);
}
.srow + .srow { margin-top: 6px; }
.srow:hover { background: var(--zg-primary-soft); border-color: var(--zg-border); transform: translateX(2px); }
.no { width: 26px; text-align: center; color: #94a3b8; font-size: 13px; }
.av {
  width: 34px; height: 34px; border-radius: 50%; color: #fff; flex: none;
  display: flex; align-items: center; justify-content: center; font-size: 15px; font-weight: 600;
}
.who { width: 170px; display: flex; align-items: center; gap: 8px; min-width: 0; }
.who .nm { font-size: 14.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.metric { display: flex; flex-direction: column; gap: 2px; width: 84px; }
.metric.kp { width: 104px; }
.metric small { font-size: 12px; color: #94a3b8; }
.metric b { font-size: 14px; color: #33415c; }
.metric b.warn { color: #ef4444; }
.metric.acc { width: 150px; }
.tags { flex: 1; min-width: 0; display: flex; gap: 5px; flex-wrap: nowrap; overflow: hidden; }
.go { margin-left: auto; color: var(--zg-primary); font-size: 13px; display: flex; align-items: center; gap: 2px; flex: none; }

.pager { display: flex; justify-content: space-between; align-items: center; padding: 10px 4px 2px; }

/* 窄屏：收敛次要列，保留姓名与关键指标 */
@media (max-width: 1200px) {
  .metric.kp, .tags { display: none; }
  .who { width: 140px; }
  .metric.acc { width: 120px; }
}
@media (max-width: 900px) {
  .metric:nth-of-type(2) { display: none; }
  .who { width: 120px; }
}
.sum { font-size: 13px; color: #64748b; }
.ctrl { display: flex; align-items: center; gap: 8px; }
.cur { font-size: 13.5px; color: var(--zg-primary); font-weight: 600; min-width: 52px; text-align: center; }
.jump { font-size: 13px; color: #64748b; margin-left: 6px; }
</style>
