<template>
  <!-- 组件3 按页缩略 + 按页重渲（模块4升级 · 规范十③）
       缩略图来自PPT页面渲染数据（PptPreview同源的cover_json），
       点击 → 播放器 seek 到 storyboard.start_sec；
       「重渲」→ POST /api/videos/{lv_id}/regen-page（只渲该页片段+重新拼接） -->
  <div class="prs" v-if="items.length">
    <div v-for="it in items" :key="it.page_no" class="prs-card" :class="{ active: it.page_no === activePage }">
      <div class="prs-thumb" :class="'lay-' + (it.layout || 'content')" @click="$emit('seek', it.start_sec)">
        <div class="prs-mini">
          <div class="prs-mini-title">{{ it.title || ('第' + it.page_no + '页') }}</div>
          <div class="prs-mini-body" v-for="(b, i) in (it.bullets || []).slice(0, 3)" :key="i">· {{ b }}</div>
        </div>
        <div class="prs-play">▶ {{ fmt(it.start_sec) }}</div>
      </div>
      <div class="prs-info">
        <span class="prs-title">{{ it.title || ('第' + it.page_no + '页') }}</span>
        <el-tag v-if="it.state === 'cached'" size="small" type="success" effect="plain">复用</el-tag>
        <el-tag v-else-if="it.state === 'rendering'" size="small" type="warning" effect="plain">渲染中</el-tag>
        <el-tag v-else-if="it.state === 'failed'" size="small" type="warning" effect="plain">重试中</el-tag>
      </div>
      <el-popconfirm :title="`仅重渲第${it.page_no}页并重新拼接成片，确认？`"
                     width="230" @confirm="$emit('regen', it.page_no)">
        <template #reference>
          <el-button size="small" text type="warning" :disabled="busyPage === it.page_no">
            {{ busyPage === it.page_no ? '提交中…' : '按页重渲' }}
          </el-button>
        </template>
      </el-popconfirm>
    </div>
  </div>
</template>

<script setup>
const props = defineProps({
  items: { type: Array, default: () => [] },   // [{page_no,start_sec,end_sec,title,thumb,state}]
  activePage: { type: Number, default: 0 },
  busyPage: { type: Number, default: 0 }
})
defineEmits(['seek', 'regen'])
const fmt = s => s == null ? '' : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
</script>

<style scoped>
.prs { display: flex; gap: 10px; overflow-x: auto; padding: 4px 2px; }
.prs-card { min-width: 148px; border: 1px solid #e2e8f0; border-radius: 10px; padding: 8px; background: #fff; font-size: 14px; display: flex; flex-direction: column; gap: 6px; }
.prs-card.active { border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, .12); }
.prs-thumb { position: relative; cursor: pointer; border-radius: 6px; overflow: hidden; background: #f1f5f9; }
.prs-mini { aspect-ratio: 16/9; padding: 6px 8px; display: flex; flex-direction: column; gap: 3px; background: linear-gradient(160deg, #f8fbff, #eef4ff); }
.lay-cover .prs-mini { background: linear-gradient(160deg, #182a60, #1e3a8a); }
.lay-cover .prs-mini-title { color: #fff; }
.lay-summary .prs-mini { background: linear-gradient(160deg, #f0fdf4, #dcfce7); }
.lay-formula .prs-mini { background: linear-gradient(160deg, #fefce8, #fef9c3); }
.prs-mini-title { font-size: 13px; font-weight: 600; color: #1e3a8a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prs-mini-body { font-size: 13px; color: #64748b; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prs-noimg { height: 76px; display: flex; align-items: center; justify-content: center; color: #94a3b8; }
.prs-play { position: absolute; right: 4px; bottom: 4px; background: rgba(15, 23, 42, .7); color: #fff; padding: 1px 6px; border-radius: 6px; font-size: 13px; }
.prs-info { display: flex; align-items: center; gap: 4px; }
.prs-title { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #334155; }
</style>
