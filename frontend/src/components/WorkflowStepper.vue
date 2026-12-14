<template>
  <!-- 教师备课链路进度条：备课/解析 → 课件 → 讲稿视频 → 内容审查 → 习题生成
       点击任一步即带 course/outline/ppt 参数跳转，减少重复下拉选择 -->
  <div v-if="store.role !== 'student'" class="wf-bar">
    <div class="wf-left">
      <span class="wf-cap">备课流程</span>
      <div class="wf-steps">
        <div v-for="(s, i) in steps" :key="s.key" class="wf-step"
             :class="{ cur: s.key === current, done: curIdx > i, locked: s.key === 'ppt' && !ctx.ppt }"
             :title="s.key === 'ppt' && !ctx.ppt ? '还没有课件，点击先去生成一份' : `跳到「${s.name}」`"
             @click="go(s)">
          <span class="n">{{ i + 1 }}</span>
          <span class="t">{{ s.name }}</span>
          <el-icon v-if="i < steps.length - 1" class="arw"><ArrowRight /></el-icon>
        </div>
      </div>
    </div>
    <div class="wf-ctx">
      <el-tag v-if="ctx.subject" size="small" effect="plain">{{ ctx.subject }}</el-tag>
      <el-tag v-if="ctx.ppt" size="small" type="success" effect="plain">课件 #{{ ctx.ppt }}</el-tag>
      <el-tag v-else-if="ctx.outline" size="small" type="info" effect="plain">大纲 #{{ ctx.outline }}</el-tag>
      <el-button v-if="hasCtx" text size="small" class="clr" @click="clear">清除</el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { WF_STEPS, loadCtx, saveCtx, clearCtx, ctxQuery } from '@/utils/workflow'

const props = defineProps({
  current: { type: String, required: true }   // prepare | ppt | lecture | review | quiz
})

const store = useUserStore()
const route = useRoute()
const router = useRouter()
const steps = WF_STEPS
const ctx = ref({})

const curIdx = computed(() => steps.findIndex(s => s.key === props.current))
const hasCtx = computed(() => !!(ctx.value.subject || ctx.value.outline || ctx.value.ppt))

/* 把路由上的上下文并回本地（从别处带参进来时也能继承） */
function syncFromRoute() {
  const patch = {}
  if (route.query.subject) patch.subject = String(route.query.subject)
  if (route.query.outline) patch.outline = +route.query.outline
  if (route.query.ppt) patch.ppt = +route.query.ppt
  if (route.query.quiz) patch.quiz = +route.query.quiz
  if (route.name === 'PPT在线编辑' && route.params.id) patch.ppt = +route.params.id
  if (route.name === '习题管理' && route.params.id) patch.quiz = +route.params.id
  ctx.value = saveCtx(patch)
}
onMounted(syncFromRoute)
watch(() => route.fullPath, syncFromRoute)

function go(s) {
  if (s.key === props.current) return
  const c = loadCtx()
  if (s.key === 'ppt' && !c.ppt) {
    ElMessage.info('还没有课件，先去生成一份 PPT')
    router.push({ path: '/teacher/ppt-generate', query: ctxQuery({ subject: c.subject }) })
    return
  }
  if (s.key === 'ppt') {
    router.push({ path: `/teacher/ppt/${c.ppt}`, query: c.subject ? { subject: c.subject } : {} })
    return
  }
  if (s.key === 'quiz') {
    router.push({ path: c.quiz ? `/teacher/quiz/${c.quiz}` : '/teacher/quiz',
                  query: c.subject ? { subject: c.subject } : {} })
    return
  }
  router.push({ path: s.path, query: ctxQuery({ subject: c.subject, ppt: c.ppt }) })
}

function clear() {
  clearCtx()
  ctx.value = {}
  ElMessage.success('已清除备课上下文')
}
</script>

<style scoped>
.wf-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  flex-wrap: wrap; margin-bottom: 14px; padding: 9px 14px;
  background: var(--zg-card); border: 1px solid var(--zg-border);
  border-radius: 12px; box-shadow: var(--zg-shadow);
}
.wf-left { display: flex; align-items: center; gap: 12px; min-width: 0; flex-wrap: wrap; }
.wf-cap { font-size: 12.5px; font-weight: 800; letter-spacing: .5px; color: var(--zg-text-sub); flex-shrink: 0; }
.wf-steps { display: flex; align-items: center; gap: 2px; flex-wrap: wrap; }
.wf-step {
  display: inline-flex; align-items: center; gap: 6px; padding: 5px 9px;
  border-radius: 8px; cursor: pointer; font-size: 13.5px; color: var(--zg-text-sub);
  transition: background .15s, color .15s; white-space: nowrap;
}
.wf-step:hover { background: var(--zg-primary-soft); color: var(--zg-primary); }
.wf-step .n {
  width: 19px; height: 19px; border-radius: 50%; font-size: 11.5px; font-weight: 700;
  display: inline-flex; align-items: center; justify-content: center;
  background: #eef2fa; color: #64748b;
}
.wf-step.done .n { background: #dcfce7; color: #15803d; }
.wf-step.cur { background: var(--zg-primary-soft); color: var(--zg-primary); font-weight: 700; }
.wf-step.cur .n { background: var(--zg-primary); color: #fff; }
.wf-step.locked { opacity: .62; }
.wf-step .arw { color: #cbd5e1; font-size: 12px; margin-left: 2px; }
.wf-ctx { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.wf-ctx .clr { color: var(--zg-text-sub); }
</style>
