<template>
  <!-- 学生首页：学习闭环 Hero → 待办指标 → 四步闭环入口 → 视频/任务双列 -->
  <div class="zg-fill-page">
    <div class="zg-hero">
      <div class="hero-txt">
        <span class="hero-badge"><el-icon :size="14"><Reading /></el-icon> 费曼学习闭环</span>
        <h1>你好，{{ store.user?.display_name }}，把学会的知识讲出来 <ZgIcon name="grad" /></h1>
        <p>看讲解 → 做习题 → 攻薄弱 → 自己当老师，每一步系统都帮你记录</p>
      </div>
      <div class="hero-actions">
        <el-button v-if="lastLearn" size="large" type="primary"
                   @click="$router.push(`/student/learn/${lastLearn.id}`)">
          <el-icon style="margin-right:6px"><VideoPlay /></el-icon>
          继续学习 · 上次看到 {{ fmtSec(lastLearn.sec) }}
        </el-button>
        <el-button size="large" @click="$router.push('/student/weakness')">
          <el-icon style="margin-right:6px"><Aim /></el-icon>攻克难关
        </el-button>
        <el-button size="large" class="is-ghost" @click="$router.push('/student/works')">
          <el-icon style="margin-right:6px"><Star /></el-icon>我的作品
        </el-button>
      </div>
    </div>

    <!-- 今日待办（加载态骨架屏） -->
    <div v-if="!loaded" class="zg-metrics">
      <div v-for="i in 5" :key="i" class="zg-metric">
        <el-skeleton :rows="1" animated style="width:100%" />
      </div>
    </div>
    <div v-else class="zg-metrics">
      <div class="zg-metric">
        <span class="mi"><ZgIcon name="tv" /></span>
        <div><div class="mn">{{ c.videos }}</div><div class="ml">可学讲解视频</div></div>
      </div>
      <div class="zg-metric clickable" @click="LOOP[1].go()">
        <span class="mi" :style="c.pending_quizzes ? { background: '#fdf4e7', color: '#d97706' } : {}"><ZgIcon name="memo" /></span>
        <div><div class="mn">{{ c.pending_quizzes }}</div><div class="ml">待完成习题</div></div>
      </div>
      <div class="zg-metric">
        <span class="mi"><ZgIcon name="target" /></span>
        <div><div class="mn">{{ c.weakness }}</div><div class="ml">薄弱知识点</div></div>
      </div>
      <div class="zg-metric">
        <span class="mi"><ZgIcon name="star" /></span>
        <div><div class="mn">{{ c.works }}</div><div class="ml">我的费曼作品</div></div>
      </div>
      <div class="zg-metric">
        <span class="mi" :style="{ background: rateColor.soft, color: rateColor.main }"><ZgIcon name="trend" /></span>
        <div><div class="mn" :style="{ color: rateColor.main }">{{ Math.round((c.avg_correct_rate || 0) * 100) }}%</div><div class="ml">我的平均正确率</div></div>
      </div>
    </div>

    <!-- 学习闭环四步（可点击直达：有数据→进具体任务，否则进对应列表页） -->
    <div class="sec-title">学习闭环</div>
    <div class="loop">
      <div v-for="(st, i) in LOOP" :key="st.name" class="loop-step" @click="goStep(st)">
        <span class="ls-no">{{ i + 1 }}</span>
        <span class="ls-ico"><el-icon><component :is="st.icon" /></el-icon></span>
        <div class="ls-body">
          <div class="ls-t">{{ st.name }}</div>
          <div class="ls-d">{{ st.desc }}</div>
        </div>
        <el-icon class="ls-arrow"><ArrowRight /></el-icon>
      </div>
    </div>

    <el-row class="zg-fill-panels" :gutter="16" style="margin-top:20px">
      <el-col :xs="24" :sm="24" :md="14">
        <div class="zg-card">
          <div class="head"><b><ZgIcon name="tv" /> 讲解视频</b><span class="sub">点击开始学习</span></div>
          <div class="vgrid">
            <el-skeleton v-if="!loaded" :rows="3" animated class="zg-skeleton" style="grid-column:1/-1" />
            <template v-else>
            <div v-for="v in videos" :key="v.id" class="vitem" @click="$router.push(`/student/learn/${v.id}`)">
              <div class="thumb">
                <span class="play"><el-icon :size="22"><VideoPlay /></el-icon></span>
                <span class="dur">{{ v.duration >= 60 ? (v.duration / 60).toFixed(0) + '′' : Math.round(v.duration) + '″' }}</span>
              </div>
              <div class="vt">{{ v.title }}</div>
            </div>
            <el-empty v-if="!videos.length" description="老师还没有发布视频" :image-size="60" style="grid-column:1/-1">
              <el-button size="small" @click="$router.push('/student/graph')">先看看课程知识图谱</el-button>
            </el-empty>
            </template>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="24" :md="10">
        <div class="zg-card">
          <div class="head"><b><ZgIcon name="memo" /> 待完成习题</b></div>
          <div v-if="quizzes.length" class="qlist">
            <div v-for="k in quizzes" :key="k.id" class="qitem">
              <div class="qi-l">
                <div class="qi-t">{{ k.title }}</div>
                <div class="qi-s">{{ k.total_score }} 分</div>
              </div>
              <el-button size="small" type="primary" round @click="$router.push(`/student/quiz/${k.id}`)">去作答</el-button>
            </div>
          </div>
          <el-empty v-else description="太棒了，没有待完成习题" :image-size="54">
            <el-button size="small" @click="$router.push('/student/weakness')">去薄弱清单巩固一下</el-button>
          </el-empty>
        </div>
        <div class="zg-card hand-card" @click="$router.push('/student/handwriting')">
          <span class="hc-ico"><ZgIcon name="write" /></span>
          <div>
            <b>手写笔记识别</b>
            <p>拍照上传 → OCR 识别 → AI 规整，一键变成学习素材</p>
          </div>
          <el-icon class="ls-arrow"><ArrowRight /></el-icon>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from'vue-router'
import { ElMessage } from'element-plus'
import { statsApi, lectureApi } from'@/api'
import { useUserStore } from'@/stores/user'
import ZgIcon from '@/components/ZgIcon.vue'

const router = useRouter()
const store = useUserStore()
const c = ref({ videos: 0, pending_quizzes: 0, works: 0, weakness: 0, avg_correct_rate: 0 })
const videos = ref([]); const quizzes = ref([])
const lastLearn = ref(null)     // 最近一次看到的断点（本地记忆）
const loaded = ref(false)

const fmtSec = s => `${Math.floor((s || 0) / 60)}:${String(Math.floor((s || 0) % 60)).padStart(2, '0')}`
/* 从本机断点记录里挑最新一条，作为「继续学习」入口 */
function findResume() {
  let best = null
  for (const v of videos.value) {
    try {
      const d = JSON.parse(localStorage.getItem(`zg_learn_${v.id}`) || 'null')
      if (d?.sec > 5 && (!best || d.ts > best.ts)) best = { id: v.id, title: v.title, sec: d.sec, ts: d.ts }
    } catch { /* ignore */ }
  }
  lastLearn.value = best
}

const LOOP = [
  { name:'看讲解', desc:'老师生成的 AI 讲解视频', icon:'VideoCamera',
    go: () => videos.value.length ? router.push(`/student/learn/${videos.value[0].id}`)
                                  : ElMessage.info('老师还没有发布讲解视频') },
  { name:'做习题', desc:'随堂检测 · 即时批改', icon:'EditPen',
    go: () => quizzes.value.length ? router.push(`/student/quiz/${quizzes.value[0].id}`)
                                   : ElMessage.success('没有待完成的习题，太棒了！') },
  { name:'攻薄弱', desc:'自动诊断 · 定向清单', icon:'Aim',
    go: () => router.push('/student/weakness') },
  { name:'讲给别人听', desc:'费曼式生成我的作品', icon:'Star',
    go: () => router.push('/student/works') }
]
const goStep = st => st.go()

const rateColor = computed(() => {
  const r = c.value.avg_correct_rate || 0
  return r >= 0.75 ? { main:'#0d9488', soft:'#e6faf7' }
       : r >= 0.5 ? { main:'#d97706', soft:'#fdf4e7' }
       : { main:'#dc2626', soft:'#fdeaea' }
})

onMounted(async () => {
  const d = await statsApi.student()
  c.value = d.cards
  videos.value = (await lectureApi.list()).filter(l => l.owner_role ==='teacher' && l.status ==='ready')
  quizzes.value = d.quizzes
  findResume()
  loaded.value = true
})
</script>

<style scoped>
.clickable { cursor: pointer; transition: transform .18s, box-shadow .18s; }
.clickable:hover { transform: translateY(-2px); box-shadow: var(--zg-shadow-hover); }
.sec-title { font-size: 15px; font-weight: 700; color: var(--zg-text-sub);
  margin: 22px 0 12px; letter-spacing: .5px; }
.loop { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.loop-step { display: flex; align-items: center; gap: 11px; padding: 16px; cursor: pointer;
  background: var(--zg-card); border: 1px solid var(--zg-border); border-radius: 14px;
  box-shadow: var(--zg-shadow); transition: transform .18s, box-shadow .18s; min-width: 0; }
.loop-step:hover { transform: translateY(-3px); box-shadow: var(--zg-shadow-hover); }
.ls-no { display: inline-flex; align-items: center; justify-content: center;
  width: 20px; height: 20px; border-radius: 6px; font-size: 11px; font-weight: 800;
  background: var(--zg-primary-soft); color: var(--zg-primary); flex-shrink: 0; }
.ls-ico { width: 42px; height: 42px; border-radius: 12px; flex-shrink: 0; font-size: 21px;
  display: flex; align-items: center; justify-content: center;
  background: var(--zg-primary-soft); color: var(--zg-primary); }
.ls-body { min-width: 0; flex: 1; }
.ls-t { font-size: 15.5px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ls-d { font-size: 12.5px; color: var(--zg-text-sub); margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ls-arrow { margin-left: auto; color: #cbd5e1; transition: .18s; flex-shrink: 0; }
.loop-step:hover .ls-arrow, .hand-card:hover .ls-arrow { transform: translateX(3px); color: var(--zg-primary); }

.vgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(145px, 1fr)); gap: 14px; margin-top: 12px; }
.vitem { cursor: pointer; transition: transform .18s; min-width: 0; }
.vitem:hover { transform: translateY(-3px); }
.thumb { position: relative; height: 92px; border-radius: 12px; overflow: hidden;
  background: linear-gradient(145deg, #0f766e, #14b8a6);
  display: flex; align-items: center; justify-content: center; }
.play { width: 44px; height: 44px; border-radius: 50%; background: rgba(255,255,255,.22);
  backdrop-filter: blur(3px); color: #fff; display: flex; align-items: center; justify-content: center; }
.dur { position: absolute; right: 8px; bottom: 8px; font-size: 12px; color: #fff;
  background: rgba(0,0,0,.35); border-radius: 6px; padding: 1px 8px; }
.vt { font-size: 14.5px; font-weight: 600; margin-top: 8px; overflow: hidden;
  text-overflow: ellipsis; white-space: nowrap; }

.qlist { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
.qitem { display: flex; align-items: center; gap: 10px; padding: 12px 14px;
  border: 1px solid var(--zg-border); border-radius: 12px; transition: .15s; }
.qitem:hover { border-color: var(--zg-primary-2); background: var(--zg-primary-soft); }
.qi-l { min-width: 0; flex: 1; }
.qi-t { font-size: 15px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qi-s { font-size: 12.5px; color: var(--zg-text-sub); }
.hand-card { display: flex; align-items: center; gap: 14px; cursor: pointer; transition: transform .18s, box-shadow .18s; }
.hand-card > div { min-width: 0; flex: 1; }
.hand-card:hover { transform: translateY(-3px); box-shadow: var(--zg-shadow-hover); }
.hand-card b { font-size: 16px; display: block; }
.hand-card p { margin: 3px 0 0; font-size: 13px; color: var(--zg-text-sub); overflow-wrap: anywhere; }
.hc-ico { font-size: 28px; flex-shrink: 0; }
@media (max-width: 1200px) { .loop { grid-template-columns: 1fr 1fr; } }
@media (max-width: 640px) { .loop { grid-template-columns: 1fr; } }
</style>
