<template>
  <!-- 组件2 按页生成进度列表（模块4升级 · 规范十②）
       每页：已复用 / 渲染中 / 完成 / 失败(原因) ，失败页可单页重试。
       数据：轮询 GET /api/videos/{lesson_video_id}/status -->
  <div class="pgp" v-if="lv">
    <div class="pgp-head">
      <b>按页进度</b>
      <el-tag size="small" :type="statusTag">{{ lv.status }}</el-tag>
      <span class="sub" v-if="lv.status === 'done'">
        复用 {{ lv.reused_count }} 页 · 新渲 {{ lv.rendered_count }} 页 ·
        节省 {{ (lv.saved_ms / 1000).toFixed(0) }}s
      </span>
    </div>
    <div class="pgp-list">
      <div v-for="p in pages" :key="p.page_no" class="pgp-item" :class="'st-' + p.state">
        <span class="no">第{{ p.page_no }}页</span>
        <span class="st">
          <template v-if="p.state === 'cached'"><ZgIcon name="bolt" /> 已复用</template>
          <template v-else-if="p.state === 'rendering'"><i class="spin"></i> 渲染中</template>
          <template v-else-if="p.state === 'queued'"><ZgIcon name="wait" /> 排队</template>
          <template v-else-if="p.state === 'done'"><ZgIcon name="check" /> 完成</template>
          <template v-else-if="p.state === 'failed'">↻ 自动重试中</template>
        </span>
        <span class="time" v-if="p.end_sec">{{ fmt(p.start_sec) }}→{{ fmt(p.end_sec) }}</span>
        <el-button v-if="p.state === 'failed'" size="small" type="warning" text
                   @click="$emit('retry', p.page_no)">立即重试本页</el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { lessonApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'

const props = defineProps({ lvId: { type: Number, default: 0 } })
const emit = defineEmits(['retry','done'])
const lv = ref(null); let timer = null

const pages = computed(() => lv.value?.pages || [])
const statusTag = computed(() => ({
  done:'success', failed:'danger', composing:'primary', rendering:'warning'
}[lv.value?.status] ||'info'))
const fmt = s => s == null ?'' : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2,'0')}`

async function poll() {
  if (!props.lvId) return
  try {
    lv.value = await lessonApi.status(props.lvId)
    if (lv.value.status ==='done') {
      stop()
      const total = pages.value.length || 1
      const cached = pages.value.filter(p => p.state ==='cached').length
      lv.value._reuse_rate = Math.round(cached / total * 100)
      emit('done', lv.value)         // 上报整体复用率，父组件刷新成片
    }
    if (lv.value.status ==='failed') stop()
  } catch (e) { /* 单次轮询失败不打断循环，下轮继续 */ }
}
function stop() { clearInterval(timer); timer = null }

watch(() => props.lvId, v => { stop(); lv.value = null; if (v) { poll(); timer = setInterval(poll, 2000) } })
onBeforeUnmount(stop)
</script>

<style scoped>
.pgp { font-size: 14px; }
.pgp-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.pgp-head .sub { color: #15803d; font-size: 14px; }
.pgp-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 6px; }
.pgp-item { display: flex; align-items: center; gap: 8px; padding: 6px 10px; border-radius: 8px; background: #f8fafc; border: 1px solid #e2e8f0; }
.pgp-item .no { color: #475569; min-width: 44px; }
.st-cached { background: #ecfdf5; border-color: #a7f3d0; } .st-cached .st { color: #059669; }
.st-done { background: #f0fdf4; border-color: #bbf7d0; } .st-done .st { color: #16a34a; }
.st-rendering { background: #eff6ff; border-color: #bfdbfe; } .st-rendering .st { color: #2563eb; }
.st-failed { background: #fef2f2; border-color: #fecaca; } .st-failed .st { color: #dc2626; }
.reason { color: #dc2626; font-size: 13px; max-width: 90px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.time { color: #94a3b8; font-size: 13px; margin-left: auto; }
.spin { display: inline-block; width: 10px; height: 10px; border: 2px solid #2563eb; border-top-color: transparent; border-radius: 50%; animation: rot 0.8s linear infinite; vertical-align: -1px; }
@keyframes rot { to { transform: rotate(360deg) } }
</style>
