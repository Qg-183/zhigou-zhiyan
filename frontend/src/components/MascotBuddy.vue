<template>
  <!-- 登录后的全局吉祥物「知麟」：常驻左侧栏底部，随登录角色自动换装；
       点一下换一个该角色的专属动作。侧栏收起时一并隐藏，不挤占内容区。 -->
  <div v-show="!collapsed" class="mb" :class="store.role" @click="playNext">
    <canvas ref="cv" class="mb-cv" aria-label="系统吉祥物知麟"></canvas>
    <div class="mb-cap">
      <b>知麟</b>
      <span>{{ roleName }}</span>
      <i class="mb-tip">{{ tip }}</i>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import { ensureMascot } from '@/utils/mascotLoader'

const props = defineProps({ collapsed: { type: Boolean, default: false } })
const store = useUserStore()
const cv = ref(null)
const tip = ref('点我换动作')

const roleName = computed(() => ({ teacher: '教师端', student: '学生端', admin: '管理端' }[store.role] || ''))

let mascot = null
let idx = 0

function actionIds(role) {
  const M = window.Mascot
  return (M && M.ROLES && M.ROLES[role] && M.ROLES[role].actions) || []
}
function playAction(i) {
  if (!mascot) return
  const ids = actionIds(store.role)
  if (!ids.length) return
  const id = ids[((i % ids.length) + ids.length) % ids.length]
  mascot.play(id)
  const label = (window.Mascot.ACTIONS[id] && window.Mascot.ACTIONS[id].label) || ''
  tip.value = label ? `${label} · 点我换动作` : '点我换动作'
}
function playNext() {
  idx += 1
  playAction(idx)
}

onMounted(async () => {
  try {
    await ensureMascot(store.role)
    if (!cv.value) return
    mascot = window.Mascot.create({
      canvas: cv.value, role: store.role, view: 'bust', zoom: 1.12
    })
    mascot.start()
    playAction(0)
  } catch (err) {
    console.warn('[吉祥物] 初始化失败：', err)
  }
})

watch(() => store.role, (r) => {
  if (!mascot) return
  mascot.setRole(r)
  idx = 0
  playAction(0)
})

onBeforeUnmount(() => {
  if (mascot) { mascot.dispose(); mascot = null }
})
</script>

<style scoped lang="scss">
.mb {
  position: relative; margin: 0 12px 8px; padding: 4px 6px 6px; border-radius: 14px;
  background: rgba(255,255,255,.04);
  border: 1px solid rgba(255,255,255,.07);
  cursor: pointer; user-select: none; transition: border-color .2s, background .2s;
}
.mb:hover { border-color: rgba(255,255,255,.16); }
.mb.student { background: rgba(14,165,233,.07); }
.mb.admin   { background: rgba(245,158,11,.07); }
.mb-cv { display: block; width: 100%; height: 118px; }
.mb-cap { display: flex; align-items: baseline; gap: 6px; padding: 0 5px; color: #c7d2fe; font-size: 11.5px; }
.mb-cap b { font-size: 12.5px; color: #fff; letter-spacing: .5px; }
.mb-cap span { color: #8b9ad6; }
.mb-tip { margin-left: auto; font-style: normal; font-size: 10px; color: #5f6ea8; }
@media (max-height: 800px) { .mb-cv { height: 96px; } .mb-tip { display: none; } }
</style>
