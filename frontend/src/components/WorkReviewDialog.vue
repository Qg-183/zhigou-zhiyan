<template>
  <!-- 教师点评费曼作品：视频时间轴打点批注 + AI 辅助评语（可编辑后保存） -->
  <el-dialog :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)"
             :title="`点评作品 · ${work?.title || ''}`" width="860px" top="6vh">
    <div class="wr-grid">
      <div class="wr-video">
        <video v-if="work?.video_url" ref="videoEl" :src="work.video_url" controls
               class="player" @timeupdate="onTime" />
        <el-empty v-else description="该作品仅有 PPT，无讲解视频" :image-size="70" />
        <div v-if="work?.video_url" class="mark-row">
          <span class="cur">{{ fmt(cur) }}</span>
          <el-input v-model="markText" size="small" placeholder="写这一拍的批注，如：这里应先给结论" />
          <el-button size="small" type="warning" :disabled="!markText.trim()" @click="addMark">
            打点批注
          </el-button>
        </div>
      </div>

      <div class="wr-side">
        <div class="ttl">时间轴批注（{{ marks.length }}）</div>
        <div class="marks">
          <div v-for="(m, i) in marks" :key="i" class="mark">
            <el-button link type="primary" size="small" @click="seek(m.sec)">{{ fmt(m.sec) }}</el-button>
            <span class="mk-text">{{ m.text }}</span>
            <el-button link type="danger" size="small" @click="marks.splice(i, 1)">删</el-button>
          </div>
          <el-empty v-if="!marks.length" description="播放视频，在关键处打点批注" :image-size="44" />
        </div>
        <el-divider />
        <div class="ttl">教师评语</div>
        <el-input v-model="comment" type="textarea" :rows="6" maxlength="600" show-word-limit
                  placeholder="先肯定亮点，再指出最该改进的一处，给出可执行建议" />
        <div class="acts">
          <el-button size="small" :loading="aiBusy" @click="aiComment">AI 辅助评语</el-button>
          <el-button size="small" type="primary" :loading="saving" @click="save">保存点评</el-button>
        </div>
      </div>
    </div>
  </el-dialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { workApi } from '@/api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  work: { type: Object, default: null }
})
const emit = defineEmits(['update:modelValue', 'saved'])

const videoEl = ref(null)
const cur = ref(0)
const marks = ref([])
const comment = ref('')
const markText = ref('')
const aiBusy = ref(false)
const saving = ref(false)

watch(() => props.work, w => {
  marks.value = JSON.parse(JSON.stringify(w?.annotations || []))
  comment.value = w?.teacher_comment || ''
  markText.value = ''
  cur.value = 0
}, { immediate: true })

const fmt = s => `${Math.floor((s || 0) / 60)}:${String(Math.floor((s || 0) % 60)).padStart(2, '0')}`
const onTime = () => { cur.value = videoEl.value?.currentTime || 0 }
function seek(sec) {
  if (!videoEl.value) return
  videoEl.value.currentTime = Math.max(0, sec || 0)
  videoEl.value.play?.()
}
function addMark() {
  const text = markText.value.trim()
  if (!text) return
  marks.value.push({ sec: Math.round(cur.value * 100) / 100, text })
  marks.value.sort((a, b) => a.sec - b.sec)
  markText.value = ''
}

async function aiComment() {
  if (!props.work?.id) return
  aiBusy.value = true
  try {
    const r = await workApi.review(props.work.id, {
      ai_assist: 1, annotations: marks.value, comment: comment.value
    })
    comment.value = r.comment || comment.value
    ElMessage.success('AI 评语已生成，可继续修改后保存')
  } catch { /* 拦截器已提示 */ } finally { aiBusy.value = false }
}

async function save() {
  if (!props.work?.id) return
  saving.value = true
  try {
    await workApi.review(props.work.id, {
      comment: comment.value, annotations: marks.value
    })
    ElMessage.success('点评已保存，学生端会看到评语与时间轴批注')
    emit('saved', { id: props.work.id, annotations: marks.value, teacher_comment: comment.value })
    emit('update:modelValue', false)
  } catch { /* 拦截器已提示 */ } finally { saving.value = false }
}
</script>

<style scoped>
.wr-grid { display: grid; grid-template-columns: 1.15fr 1fr; gap: 16px; }
.wr-video { min-width: 0; }
.player { width: 100%; border-radius: 10px; background: #0f172a; max-height: 380px; }
.mark-row { display: flex; align-items: center; gap: 8px; margin-top: 10px; }
.mark-row .cur { font-variant-numeric: tabular-nums; font-size: 13px; color: #475569; flex-shrink: 0; }
.wr-side { min-width: 0; }
.ttl { font-size: 13.5px; font-weight: 700; color: #334155; margin-bottom: 8px; }
.marks { max-height: 220px; overflow: auto; }
.mark { display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px; border-radius: 8px; background: #f8fafc; margin-bottom: 6px; }
.mk-text { flex: 1; font-size: 13.5px; color: #334155; line-height: 1.5; overflow-wrap: anywhere; }
.acts { display: flex; justify-content: flex-end; gap: 8px; margin-top: 10px; }
@media (max-width: 900px) { .wr-grid { grid-template-columns: 1fr; } }
</style>
