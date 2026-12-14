<template>
  <!-- 通用教学视频播放器：快进快退=拖动进度条（原生 seek）· 倍速播放 · 时间显示
       对播放器页（VideoLearn）：emit time 事件供 PPT 同步翻页；seek() 方法供外部定点跳转 -->
  <div class="vp">
    <video ref="el" :src="src" controls style="width:100%;border-radius:10px;background:#000"
           @timeupdate="onTime" @loadedmetadata="$emit('loaded', $event)" />
    <div class="bar">
      <div class="speed">
        <span class="lab">倍速</span>
        <el-radio-group v-model="rate" size="small" @change="applyRate">
          <el-radio-button v-for="r in RATES" :key="r" :value="r">{{ r }}×</el-radio-button>
        </el-radio-group>
      </div>
      <span class="lab2">直接拖动下方进度条即可快进 / 回退</span>
      <div class="time"><b>{{ fmt(cur) }}</b> / {{ fmt(dur) }}</div>
    </div>
    <!-- 章节分段条：给了 segments 就渲染（点击=精确跳到该点，也方便长课快速定位） -->
    <div v-if="segments?.length" class="seg">
      <i v-for="(s, i) in segments" :key="i" :class="{ on: cur >= s.start && cur < (s.end ?? Infinity) }"
         :style="{ flexGrow: Math.max(s.end - s.start, 1) }"
         :title="`${s.label || (s.start + 's')} → ${s.end}s`" @click="seek(s.start + 0.1)" />
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'

const props = defineProps({
  src: { type: String, required: true },
  segments: { type: Array, default: null }   // [{start,end,label?}] 可选分段
})
const emit = defineEmits(['time', 'loaded'])
const RATES = [0.75, 1, 1.25, 1.5, 2]

const el = ref(null); const rate = ref(1); const cur = ref(0); const dur = ref(0)

function onTime(e) {
  cur.value = e.target.currentTime
  dur.value = e.target.duration || 0
  emit('time', cur.value)
}
function applyRate() { if (el.value) el.value.playbackRate = rate.value }
function seek(sec) {
  if (!el.value) return
  el.value.currentTime = sec
  el.value.play()
}
/* 抓当前帧 → JPEG dataURL（视频学习页截图笔记用） */
function snapshot(quality = 0.85) {
  const v = el.value
  if (!v || !v.videoWidth) return ''
  const c = document.createElement('canvas')
  c.width = v.videoWidth; c.height = v.videoHeight
  c.getContext('2d').drawImage(v, 0, 0)
  return c.toDataURL('image/jpeg', quality)
}
const fmt = s => `${Math.floor((s || 0) / 60)}:${String(Math.floor((s || 0) % 60)).padStart(2, '0')}`
defineExpose({ seek, snapshot })
</script>

<style scoped>
.vp { width: 100%; }
.bar { display: flex; align-items: center; gap: 16px; margin-top: 10px; flex-wrap: wrap; }
.speed { display: flex; align-items: center; gap: 8px; }
.lab { font-size: 14.5px; color: #475569; font-weight: 600; }
.lab2 { font-size: 13.5px; color: #94a3b8; }
.time { margin-left: auto; font-size: 15px; color: #334155; font-family: monospace; }
.time b { color: var(--zg-primary); }
.seg { display: flex; gap: 3px; margin-top: 10px; }
.seg i { height: 9px; border-radius: 5px; background: #cbd5e1; cursor: pointer; min-width: 8px;
  transition: background .15s; }
.seg i:hover { background: var(--zg-primary-light); }
.seg i.on { background: var(--zg-primary-light); }
</style>
