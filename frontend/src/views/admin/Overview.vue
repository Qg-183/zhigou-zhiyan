<template>
  <!-- 管理员学情总览：按班级/老师筛选 → 学生/教师两组概览 → 点行进个人详情 -->
  <div class="page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">学情总览</h2>
        <p class="zg-page-sub">选择班级/老师筛选 → 点学生查看学习真实情况 · 点老师查看教学投入与效果</p>
      </div>
      <div class="filters">
        <el-select v-model="f.class" placeholder="全部班级" clearable size="small" style="width:140px" @change="load">
          <el-option v-for="c in classes" :key="c" :label="c" :value="c" />
        </el-select>
        <el-select v-model="f.teacher" placeholder="全部老师" clearable size="small" style="width:140px" @change="load">
          <el-option v-for="t in teacherOpts" :key="t.id" :label="t.name" :value="t.id" />
        </el-select>
      </div>
    </div>

    <el-tabs v-model="tab" class="tabs">
      <!-- 学生 -->
      <el-tab-pane :label="`学生学习情况（${students.length}）`" name="student">
        <div class="zg-card tbl">
          <el-table :data="students" size="small" height="100%" @row-click="openStudent"
                    style="cursor:pointer">
            <el-table-column prop="name" label="姓名" width="110" />
            <el-table-column prop="class_name" label="班级" width="130" />
            <el-table-column label="作答次数" width="90">
              <template #default="{ row }">{{ row.attempts }}</template>
            </el-table-column>
            <el-table-column label="平均正确率" width="140">
              <template #default="{ row }">
                <el-progress :percentage="Math.round(row.correct_rate * 100)" :stroke-width="9"
                             :color="accColor(row.correct_rate)" />
              </template>
            </el-table-column>
            <el-table-column prop="avg_score" label="平均分" width="90" />
            <el-table-column prop="weak_count" label="薄弱点" width="80" />
            <el-table-column prop="works" label="费曼作品" width="90" />
            <el-table-column label="">
              <template #default>
                <el-button size="small" text type="primary">详情 →</el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="!students.length" description="该筛选下暂无学生数据" :image-size="60" />
        </div>
      </el-tab-pane>

      <!-- 教师 -->
      <el-tab-pane :label="`教师教学情况（${teachers.length}）`" name="teacher">
        <div class="zg-card tbl">
          <el-table :data="teachers" size="small" height="100%" @row-click="openTeacher"
                    style="cursor:pointer">
            <el-table-column prop="name" label="教师" width="130" />
            <el-table-column prop="ppts" label="课件" width="80" />
            <el-table-column prop="videos" label="成片视频" width="90" />
            <el-table-column prop="quizzes" label="试卷" width="70" />
            <el-table-column prop="attempts" label="学生作答量" width="110" />
            <el-table-column label="其课程正确率" width="150">
              <template #default="{ row }">
                <el-progress :percentage="Math.round(row.student_acc * 100)" :stroke-width="9"
                             :color="accColor(row.student_acc)" />
              </template>
            </el-table-column>
            <el-table-column label="">
              <template #default>
                <el-button size="small" text type="primary">详情 →</el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="!teachers.length" description="暂无教师数据" :image-size="60" />
        </div>
      </el-tab-pane>
    </el-tabs>

    <!-- 学生详情抽屉 -->
    <el-drawer v-model="sDrawer" size="520px">
      <template #header>
        <span class="dh"><ZgIcon name="student" /> {{ sd.student?.name || '' }}<em>{{ sd.student?.class_name || '' }}</em></span>
      </template>
      <template v-if="sd.student">
        <h4>薄弱知识点（按掌握度排序）</h4>
        <el-empty v-if="!sd.weakness.length" description="暂无薄弱记录" :image-size="40" />
        <div v-for="w in sd.weakness" :key="w.tag" class="wk">
          <span>{{ w.tag }}</span>
          <el-progress :percentage="Math.round(w.theta * 100)" :stroke-width="8" style="width:150px"
                       :color="accColor(w.theta)" />
          <small>错{{ w.errors }}次</small>
        </div>
        <h4>费曼作品（{{ sd.works.length }}）</h4>
        <div v-for="w in sd.works" :key="w.id" class="wk">
          <span>{{ w.title }}</span>
          <el-tag size="small" :type="w.has_video ? 'success' : 'info'">{{ w.has_video ? '有视频' : '仅PPT' }}</el-tag>
          <el-tag v-if="w.reviewed" size="small">已点评</el-tag>
        </div>
        <h4>作答记录（近 {{ sd.attempts.length }} 次）</h4>
        <div v-for="a in sd.attempts" :key="a.id" class="att">
          <div class="att-h">
            <b>{{ a.quiz }}</b>
            <span class="score">{{ a.score }} 分 · 对{{ a.correct }}/共{{ a.total }}</span>
            <small>{{ a.started_at }}</small>
          </div>
          <div v-if="a.wrong_tags.length" class="tags">
            错点：<el-tag v-for="t in a.wrong_tags" :key="t" size="small" type="danger" effect="plain">{{ t }}</el-tag>
          </div>
        </div>
      </template>
    </el-drawer>

    <!-- 教师详情抽屉 -->
    <el-drawer v-model="tDrawer" size="560px">
      <template #header>
        <span class="dh"><ZgIcon name="teacher" /> {{ td.teacher?.name || '' }}</span>
      </template>
      <template v-if="td.teacher">
        <div class="stats">
          <span>课件 <b>{{ td.stats.ppts }}</b></span>
          <span>成片 <b>{{ td.stats.videos }}</b></span>
          <span>试卷 <b>{{ td.stats.quizzes }}</b></span>
          <span>待点评作品 <b>{{ td.stats.works_pending }}</b></span>
        </div>
        <h4>所出试卷的班级作答效果</h4>
        <el-empty v-if="!td.quizzes.length" description="还没有出过试卷" :image-size="40" />
        <div v-for="q in td.quizzes" :key="q.id" class="quiz">
          <div class="quiz-h"><b>{{ q.title }}</b>
            <el-tag size="small" :type="q.status === 'published' ? 'success' : 'info'">{{ q.status === 'published' ? '已发布' : '草稿' }}</el-tag>
            <small>{{ q.questions }}题 · {{ q.attempts }}人次作答</small>
          </div>
          <div v-for="bc in q.by_class" :key="bc.class" class="bc">
            {{ bc.class }}：均分 {{ bc.avg_score }} ·
            正确率 <b :style="{ color: accColor(bc.correct_rate) }">{{ Math.round(bc.correct_rate * 100) }}%</b>
            （{{ bc.students }}人）
          </div>
        </div>
        <h4>成片视频（{{ td.videos.length }}）</h4>
        <div v-for="v in td.videos.slice(0, 8)" :key="v.id" class="vid">
          <ZgIcon name="film" /> {{ v.title }} · {{ v.duration }}min · {{ v.created_at }}
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { adminApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'

const f = reactive({ class:'', teacher:'' })
const tab = ref('student')
const classes = ref([]), teacherOpts = ref([])
const students = ref([]), teachers = ref([])
const sDrawer = ref(false), sd = ref({})
const tDrawer = ref(false), td = ref({})
const accColor = a => a >= 0.75 ?'#22c55e' : a >= 0.5 ?'#f59e0b' :'#ef4444'

async function load() {
  const d = await adminApi.overview({ class: f.class, teacher: f.teacher })
  classes.value = d.classes; teacherOpts.value = d.teachers
  students.value = d.student_rows; teachers.value = d.teacher_rows
}
onMounted(load)
async function openStudent(row) {
  sd.value = await adminApi.overviewStudent(row.id)
  sDrawer.value = true
}
async function openTeacher(row) {
  td.value = await adminApi.overviewTeacher(row.id)
  tDrawer.value = true
}
</script>

<style scoped>
.dh { display: inline-flex; align-items: center; gap: 8px; font-size: 16px; font-weight: 700; color: var(--zg-text); }
.dh em { font-style: normal; font-size: 13px; font-weight: 400; color: var(--zg-text-sub); margin-left: 4px; }
.page { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px; flex: none; }
.filters { display: flex; gap: 10px; }
.tabs { margin-top: 4px; flex: 1; min-height: 0; display: flex; flex-direction: column; }
.tabs :deep(.el-tabs__content) { flex: 1; min-height: 0; }
.tabs :deep(.el-tab-pane) { height: 100%; }
.tabs :deep(.tbl) { height: 100%; display: flex; flex-direction: column; }
.tabs :deep(.tbl .el-table) { flex: 1; min-height: 0; }
h4 { margin: 16px 0 8px; font-size: 14.5px; color: var(--zg-primary); }
.wk { display: flex; align-items: center; gap: 10px; padding: 6px 0; font-size: 14px; color: #33415c; border-bottom: 1px dashed var(--zg-border); }
.wk small { color: #94a3b8; margin-left: auto; }
.att { background: #f5f8ff; border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; }
.att-h { display: flex; align-items: baseline; gap: 10px; font-size: 14px; }
.att-h .score { color: var(--zg-primary); font-weight: 600; }
.att-h small { color: #94a3b8; margin-left: auto; }
.tags { margin-top: 5px; font-size: 13px; color: #64748b; }
.tags .el-tag { margin-right: 5px; }
.stats { display: flex; gap: 18px; font-size: 14px; color: #475569; background: var(--zg-primary-soft); border-radius: 10px; padding: 10px 14px; }
.stats b { color: var(--zg-primary); font-size: 17px; }
.quiz { border-bottom: 1px dashed var(--zg-border); padding: 8px 0; }
.quiz-h { display: flex; align-items: center; gap: 8px; font-size: 14px; }
.quiz-h small { color: #94a3b8; margin-left: auto; }
.bc { font-size: 13.5px; color: #475569; padding: 3px 0 3px 12px; }
.vid { font-size: 13.5px; color: #475569; padding: 5px 0; border-bottom: 1px dashed var(--zg-border); }
</style>
