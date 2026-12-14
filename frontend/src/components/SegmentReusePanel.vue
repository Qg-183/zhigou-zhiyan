<template>
  <!-- 组件1 片段复用面板：选择PPT后自动预估（模块4升级 · 规范十①）
       数据：GET /api/videos/{ppt_id}/estimate + GET /api/videos/cache/stats -->
  <div class="srp">
    <div class="srp-title">
      <b>片段复用面板</b>
      <el-tag size="small" effect="plain" type="info">内容寻址缓存</el-tag>
    </div>
    <template v-if="est">
      <div class="srp-line">
        本片共 <b>{{ est.total_pages }}</b> 页 ·
        可复用 <b class="ok">{{ est.reuse_hint }}</b> 页 ·
        预计新渲 <b class="warn">{{ est.render_hint }}</b> 页
      </div>
      <div class="srp-line sub">预计耗时 ≈ {{ est.est_seconds }}s（新渲页 × 历史平均渲染时长）</div>
      <div class="srp-line sub">{{ est.note }}</div>
    </template>
    <div v-else-if="loading" class="srp-line sub">正在估算复用命中情况…</div>
    <div v-else class="srp-line sub">选择PPT后自动估算复用率</div>
    <div v-if="global" class="srp-glb">
      全局缓存：{{ global.segment_count }} 个片段 · 命中率
      <b class="ok">{{ (global.hit_rate * 100).toFixed(1) }}%</b> ·
      累计节省 {{ (global.saved_ms / 60000).toFixed(1) }} 分钟渲染
      <span v-if="global.cross_course_reuses"> · 跨课程复用 {{ global.cross_course_reuses }} 次</span>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted } from 'vue'
import { lessonApi } from '@/api'

const props = defineProps({ pptId: { type: Number, default: 0 } })
const est = ref(null); const loading = ref(false); const global = ref(null)

async function load() {
  if (!props.pptId) { est.value = null; return }
  loading.value = true
  try { est.value = await lessonApi.estimate(props.pptId) }
  catch { est.value = null }          // 失败给明确空态，不静默报错弹栈
  finally { loading.value = false }
}
async function loadGlobal() {
  try { global.value = await lessonApi.cacheStats() } catch { global.value = null }
}
watch(() => props.pptId, load)
onMounted(() => { load(); loadGlobal() })
defineExpose({ refresh: load, refreshGlobal: loadGlobal })
</script>

<style scoped>
.srp { background: linear-gradient(135deg, #eef4ff, #f7fafc); border: 1px solid #dbe6fb; border-radius: 10px; padding: 12px 16px; font-size: 14px; }
.srp-title { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.srp-line { color: #334155; }
.srp-line.sub { color: #94a3b8; font-size: 14px; margin-top: 3px; }
.ok { color: #15803d; }
.warn { color: #b45309; }
.srp-glb { margin-top: 6px; color: #475569; font-size: 14px; border-top: 1px dashed #dbe6fb; padding-top: 6px; }
</style>
