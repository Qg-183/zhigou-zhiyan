<template>
  <!-- 全局 AI 助手悬浮组件：默认收起；提示词按登录角色自动切换（无手动身份开关） -->
  <Teleport to="body">
    <!-- 右下角 3D 吉祥物「知麟」：常驻、偶尔自己表演动作；点击弹出左上侧问答框 -->
    <div ref="fabEl" class="zg-pet" :class="{ unread: unread && !open }"
         :style="{ left: pos.x + 'px', top: pos.y + 'px' }"
         title="点我和知麟聊聊" @pointerdown="onDown" @pointermove="onMove"
         @pointerup="onUp" @pointercancel="drag = null"
         @pointerenter="hintShow = true" @pointerleave="hintShow = false">
      <canvas ref="petCv" aria-label="系统吉祥物知麟"></canvas>
      <span class="pet-badge">1</span>
      <span class="pet-hint" :class="{ show: hintShow }">{{ hintText }}</span>
    </div>

    <!-- 对话面板 -->
    <div v-if="mounted" ref="panelEl" class="zg-panel" :class="{ closing }"
         :style="{ left: panelPos.x + 'px', top: panelPos.y + 'px' }" v-show="open">
      <div class="hd">
        <span class="bot" :class="botState" aria-hidden="true">
          <img v-if="petAvatar" :src="petAvatar" alt="" class="bot-face" />
          <template v-else><i class="orbit"></i><i class="core"></i></template>
        </span>
        <b>AI 助手<small>{{ roleHint }}</small></b>
        <button class="hd-btn" :class="{ on: voiceOn }"
                :title="voiceOn ? '关闭语音播报' : '开启语音播报'" @click="toggleVoice">
          <ZgIcon name="audio" />
        </button>
        <button class="hd-btn" title="清空对话" @click="clear"><ZgIcon name="trash" /></button>
        <button class="hd-btn" title="收起" @click="collapse"><ZgIcon name="close" /></button>
      </div>

      <div class="log" ref="logEl">
        <div v-for="(m, i) in msgs" :key="i" class="row" :class="m.who">
          <span class="who-chip">{{ m.who === 'm' ? 'AI' : '我' }}</span>
          <div class="bub" v-if="m.who === 'm'" v-html="md(m.text)"></div>
          <div class="bub" v-else>{{ m.text }}</div>
        </div>
        <div v-if="busy" class="row m">
          <span class="who-chip">AI</span>
          <div class="bub thinking"><i></i><i></i><i></i> 正在思考…</div>
        </div>
      </div>

      <div v-if="errText" class="errbar">
        <span><ZgIcon name="warn" /> {{ errText }}</span>
        <button @click="retry">重试</button>
        <button class="dismiss" @click="errText = ''">忽略</button>
      </div>

      <!-- 学生：看完解答仍不懂 → 一键上报老师做讲解视频 -->
      <div v-if="store.role === 'student' && lastQRef && !asked" class="ask-bar">
        <span class="ask-tip">还是没听懂？</span>
        <button class="ask-btn" :disabled="asking" @click="askTeacher">
          <template v-if="asking">提交中…</template>
          <template v-else><ZgIcon name="hand" /> 请老师讲解这个问题</template>
        </button>
      </div>
      <div v-else-if="store.role === 'student' && asked" class="ask-bar asked">
        <span><ZgIcon name="checkc" /> 已上报老师，讲解视频生成后在「我的答疑」查看</span>
      </div>

      <!-- 随当前页面变化的快捷提问胶囊 -->
      <div v-if="!busy && chipList.length" class="chips">
        <button v-for="c in chipList" :key="c" class="chip" @click="quickAsk(c)">{{ c }}</button>
      </div>

      <div class="in-row">
        <textarea ref="taEl" v-model="draft" rows="1" :maxlength="MAX"
                  placeholder="问我任何知识点或平台操作…"
                  @keydown.enter.exact.prevent="send" @input="autoGrow"></textarea>
        <span class="cnt" :class="{ warn: draft.length > MAX * 0.9 }">{{ draft.length }}/{{ MAX }}</span>
        <button class="send" :disabled="busy" @click="send" aria-label="发送">
          <svg viewBox="0 0 24 24" fill="currentColor"><path d="M2 21l21-9L2 3v7l15 2-15 2z"/></svg>
        </button>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import { useRoute } from 'vue-router'
import { assistantApi, askApi } from'@/api'
import { useUserStore } from'@/stores/user'
import { aiContext } from '@/utils/aiContext'
import { ensureMascot } from '@/utils/mascotLoader'
import ZgIcon from '@/components/ZgIcon.vue'

const store = useUserStore()
const route = useRoute()
const MAX = 500
const SIZE = 108, GAP = 10

/* 3D 宠物实例与互动 */
const petCv = ref(null)
const hintShow = ref(false)
const hintText = ref('点我提问')
let pet = null, petTimer = 0

const open = ref(false), mounted = ref(false), closing = ref(false)
const busy = ref(false), unread = ref(false)
const draft = ref(''), errText = ref('')
const voiceOn = ref(localStorage.getItem('zg_ai_voice') === '1')
const speaking = ref(false)
const botState = computed(() => busy.value ? 'thinking' : speaking.value ? 'speaking' : 'idle')
/* 问答框标题栏的吉祥物头像（与右下角 3D 吉祥物同一角色） */
const petAvatar = ref('')
function syncPetAvatar() {
  try { petAvatar.value = (window.Mascot && window.Mascot.avatar(store.role || 'student')) || '' } catch (e) { /* 忽略 */ }
}
const msgs = reactive([])
const history = reactive([])
let lastQ =''
const lastQRef = ref('')
const asked = ref(false), asking = ref(false)
async function askTeacher() {
  asking.value = true
  try {
    await askApi.create({ question: lastQRef.value, source:'assistant' })
    asked.value = true
    msgs.push({ who:'m', text:'已经把你的问题上报给老师了。\n老师审核通过后会专门为这个问题做一期讲解视频，生成好会出现在你的「我的答疑」里。' })
    nextTick(scrollBottom)
  } catch (e) {
    const detail = e?.response?.detail
    errText.value = (detail && (detail.msg || detail)) ||'提交失败，请稍后重试'
  } finally { asking.value = false }
}

const fabEl = ref(null), panelEl = ref(null), logEl = ref(null), taEl = ref(null)
const ROLE_HINT = {
  student:'通俗比喻 · 引导思考', teacher:'专业教学设计',
  admin:'平台使用答疑',
}
const roleHint = computed(() => ROLE_HINT[store.role] ||'AI 助手')

/* ---------- 场景快捷提问：随当前页面变化（2~3 个胶囊） ---------- */
const QUICK = {
  learn: ['这页的核心考点是什么？', '用一个生活例子讲清楚', '这里最容易错在哪？'],
  quiz: ['这道题考的是什么知识点？', '给我解题思路，别直接给答案', '我可能错在哪一步？'],
  weakness: ['为什么这个知识点我总错？', '用最笨的办法再讲一遍', '给我一个记忆口诀'],
  works: ['费曼讲解视频怎么讲才清楚？', '帮我设计作品的开场白'],
  prepare: ['帮我提炼这段内容的知识框架', '设计一个课堂导入案例', '这些内容适合出什么随堂题？'],
  ppt: ['这页怎么讲更通俗？', '补一个生活化案例', '设计一道随堂检测'],
  lecture: ['讲稿怎么更像老师在说话？', '这页的讲解时长怎么控制？'],
  review: ['这条表述为什么会被判存疑？', '怎么改写更严谨？'],
  default: ['平台这个功能怎么用？', '给我一个操作步骤清单']
}
const DEFAULT_STUDENT = ['这个知识点怎么理解？', '我该怎么安排复习？']
const DEFAULT_TEACHER = ['教学设计有什么建议？', '如何设计分层练习？']

function sceneKey() {
  const p = route.path
  if (/^\/student\/learn\//.test(p)) return 'learn'
  if (/^\/student\/quiz\//.test(p)) return 'quiz'
  if (p === '/student/weakness') return 'weakness'
  if (p === '/student/works') return 'works'
  if (p === '/teacher/prepare') return 'prepare'
  if (/^\/teacher\/ppt\//.test(p)) return 'ppt'
  if (p === '/teacher/lecture' || p === '/teacher/micro') return 'lecture'
  if (p === '/teacher/review') return 'review'
  return 'default'
}
const chipList = computed(() => {
  const key = sceneKey()
  if (key === 'default') {
    return store.role === 'student' ? DEFAULT_STUDENT : (store.role === 'teacher' ? DEFAULT_TEACHER : QUICK.default)
  }
  return QUICK[key] || []
})
function quickAsk(q) {
  if (busy.value) return
  draft.value = q
  send()
}
/* 当前页面业务上下文（由各页面写入 aiContext，path 不匹配则视为过期不发送） */
function buildContext() {
  const ctx = { page: String(route.name || ''), path: route.path }
  if (aiContext.path === route.path) {
    if (aiContext.title) ctx.title = String(aiContext.title).slice(0, 120)
    if (aiContext.detail) ctx.detail = String(aiContext.detail).slice(0, 400)
  }
  return ctx
}

/* ---------- 位置：默认右下角，拖拽持久化 ---------- */
const pos = reactive(loadPos())
const panelPos = reactive({ x: 0, y: 0 })
function loadPos() {
  try {
    const p = JSON.parse(localStorage.getItem('zg_ai_pos') ||'null')
    if (p && isFinite(p.x) && isFinite(p.y)) return clamp(p)
  } catch (e) {}
  return { x: innerWidth - SIZE - 20, y: innerHeight - SIZE - 34 }
}
function clamp(p) {
  return {
    x: Math.min(Math.max(p.x, 8), innerWidth - SIZE - 8),
    y: Math.min(Math.max(p.y, 8), innerHeight - SIZE - 8),
  }
}
function placePanel() {
  const pw = Math.min(380, innerWidth - 16), ph = Math.min(540, innerHeight - 16)
  if (innerWidth <= 520) {           // 移动端：近全屏居中
    panelPos.x = (innerWidth - pw) / 2; panelPos.y = (innerHeight - ph) / 2; return
  }
  /* 面板放在机器人「左上角」，像机器人正在回答 */
  let x = pos.x - pw - GAP
  if (x < 8) x = pos.x + SIZE - pw            // 放不下就盖在机器人上方
  x = Math.max(8, Math.min(x, innerWidth - pw - 8))
  let y = pos.y - ph - 10
  y = Math.max(8, Math.min(y, innerHeight - ph - 8))
  panelPos.x = x; panelPos.y = y
}

/* ---------- 拖拽 / 点击（6px 阈值） ---------- */
let drag = null
function onDown(e) {
  drag = { sx: e.clientX, sy: e.clientY, ox: pos.x, oy: pos.y, moved: false }
  fabEl.value.setPointerCapture(e.pointerId)
}
function onMove(e) {
  if (!drag) return
  const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy
  if (!drag.moved && Math.hypot(dx, dy) < 6) return
  drag.moved = true
  const p = clamp({ x: drag.ox + dx, y: drag.oy + dy })
  pos.x = p.x; pos.y = p.y
  if (open.value) placePanel()
}
function onUp() {
  if (!drag) return
  const wasDrag = drag.moved
  drag = null
  if (wasDrag) { localStorage.setItem('zg_ai_pos', JSON.stringify({ ...pos })); return }
  open.value ? collapse() : expand()
}

function expand() {
  mounted.value = true
  closing.value = false
  open.value = true
  unread.value = false
  placePanel()
  petAct('greet')
  nextTick(() => { scrollBottom(); taEl.value?.focus() })
}
function collapse() {
  stopSpeak()
  closing.value = true
  setTimeout(() => { open.value = false; closing.value = false }, 170)
}

/* ---------- 语音播报（可选开关） ---------- */
function toggleVoice() {
  voiceOn.value = !voiceOn.value
  localStorage.setItem('zg_ai_voice', voiceOn.value ? '1' : '0')
  if (!voiceOn.value) stopSpeak()
}
function stopSpeak() {
  speaking.value = false
  try { window.speechSynthesis?.cancel() } catch { /* 忽略 */ }
}
function speak(text) {
  if (!voiceOn.value || !text || !window.speechSynthesis) return
  try {
    window.speechSynthesis.cancel()
    const plain = String(text).replace(/<[^>]+>/g, '')
      .replace(/[*`#]/g, '').replace(/\s+/g, ' ').trim()
    const u = new SpeechSynthesisUtterance(plain)
    u.lang = 'zh-CN'
    u.rate = 1.02
    u.onstart = () => { speaking.value = true }
    u.onend = () => { speaking.value = false }
    u.onerror = () => { speaking.value = false }
    window.speechSynthesis.speak(u)
  } catch { speaking.value = false }
}

/* ---------- 消息 ---------- */
const esc = s => s.replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' }[c]))
function md(s) {   // 三段式（结论/解析/例子）结构化渲染 + 粗体/行内码
  let h = esc(s).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>').replace(/`([^`]+)`/g,'<code>$1</code>')
  // 兼容纯文本「结论：/解析：/例子：」标签（无 markdown 加粗时也能分块）
  h = h.replace(/(^|\n)(结论|解析|例子)(：|:)/g, (_, p, k) => `${p}<b>${k}：</b>`)
  if (/<b>(结论|解析|例子)/.test(h)) {
    h ='<span class="sec">' + h.replace(/<b>(结论|解析|例子)(：|:)?<\/b>/g,
      (_, k) =>'</span><span class="sec"><b>' + k +'：</b>') +'</span>'
  }
  return h
}
function scrollBottom() { if (logEl.value) logEl.value.scrollTop = 1e9 }

async function send() {
  if (busy.value) return
  const text = draft.value.trim()
  if (!text) { errText.value ='请输入问题内容'; setTimeout(() => errText.value ='', 2500); return }
  if (text.length > MAX) { errText.value = `问题过长（限 ${MAX} 字）`; return }
  if (/^[?？。！!，,\s~～.-]+$/.test(text)) { errText.value ='请输入具体的问题'; return }
  errText.value =''
  msgs.push({ who:'u', text })
  draft.value =''; autoGrow()
  lastQ = text
  lastQRef.value = text
  asked.value = false    // 新问题重新提供上报入口
  busy.value = true
  petAct('think')
  try {
    const r = await assistantApi.chat({ message: text, history: history.slice(-24), context: buildContext() })
    msgs.push({ who:'m', text: r.answer })
    speak(r.answer)
    history.push({ role:'user', content: text }, { role:'assistant', content: r.answer })
    if (history.length > 24) history.splice(0, history.length - 24)
    if (!open.value) { unread.value = true; petAct('happy') }
    else petAct(speaking.value ? 'talk' : 'happy')
  } catch (e) {
    const detail = e?.response?.detail
    errText.value = (detail && (detail.msg || detail)) ||'网络异常，请稍后重试'
    petAct('oops')
  } finally {
    busy.value = false
    nextTick(scrollBottom)
  }
}
function retry() { if (lastQ) { draft.value = lastQ; send() } }
function clear() { msgs.splice(0); history.splice(0); errText.value =''; stopSpeak() }

function autoGrow(e) {
  const ta = taEl.value; if (!ta) return
  ta.style.height ='auto'
  ta.style.height = Math.min(ta.scrollHeight, 110) +'px'
}

watch(open, v => { if (v) nextTick(scrollBottom) })

/* ---------- 3D 宠物：初始化 / 互动动作 / 随机自我表演 ---------- */
const PET_ACTS = {
  teacher: ['nod', 'present', 'lecture', 'bow'],
  student: ['wave', 'cheer', 'think', 'groove'],
  admin: ['scan', 'approve', 'dispatch', 'alert']
}
function petAct(kind) {
  if (!pet) return
  const r = store.role || 'student'
  if (kind === 'greet') { pet.setMood('idle'); pet.play(r === 'student' ? 'wave' : r === 'teacher' ? 'nod' : 'approve') }
  else if (kind === 'think') { pet.setMood('thinking') }
  else if (kind === 'talk') { pet.setMood('idle'); pet.play('lecture'); }
  else if (kind === 'happy') { pet.setMood('idle'); pet.play(r === 'student' ? 'cheer' : r === 'teacher' ? 'present' : 'approve') }
  else if (kind === 'oops') { pet.setMood('error'); setTimeout(() => pet && pet.setMood('idle'), 2600) }
}
function petIdleShow() {
  if (!pet) return
  const list = PET_ACTS[store.role] || PET_ACTS.student
  pet.play(list[Math.floor(Math.random() * list.length)])
  hintText.value = (window.Mascot?.ACTIONS[pet.currentAction()]?.label) || '点我提问'
}
async function initPet() {
  try {
    await ensureMascot(store.role || 'student')
    if (!petCv.value || pet) return
    pet = window.Mascot.create({ canvas: petCv.value, role: store.role || 'student', view: 'full', zoom: 0.94 })
    pet.start()
    pet.play(store.role === 'student' ? 'wave' : 'nod')
    syncPetAvatar(); setTimeout(syncPetAvatar, 900)   // 头像图加载完再取一次
    /* 每 9~16 秒自己换一个动作 */
    petTimer = setInterval(() => {
      if (!pet || document.hidden) return
      if (!pet.currentAction()) petIdleShow()
    }, 4000)
  } catch (e) { console.warn('[知麟宠物] 初始化失败', e) }
}
watch(() => store.role, r => { if (pet && r) { pet.setRole(r); petAct('greet'); syncPetAvatar(); setTimeout(syncPetAvatar, 900) } })

/* 页面内「问 AI」按钮通过全局事件唤起助手并直接提问 */
function onExternalAsk(e) {
  const q = e?.detail?.q
  if (!q) return
  if (!open.value) expand()
  draft.value = String(q).slice(0, MAX)
  nextTick(send)
}

onMounted(() => {
  msgs.push({ who:'m', text:'你好！我是平台 AI 助手，已按你的登录身份调整回答风格。知识点问题我会按「结论 → 解析 → 例子」回答～' })
  initPet()
  addEventListener('resize', () => {
    const p = clamp({ ...pos }); pos.x = p.x; pos.y = p.y
    if (open.value) placePanel()
  })
  window.addEventListener('zg-ai-ask', onExternalAsk)
})
onBeforeUnmount(() => {
  window.removeEventListener('zg-ai-ask', onExternalAsk)
  clearInterval(petTimer)
  if (pet) { pet.dispose(); pet = null }
})
</script>

<style scoped>
/* 入口：右下角 3D 宠物 */
.zg-pet { position: fixed; z-index: 100000; width: 108px; height: 108px; cursor: pointer;
  touch-action: none; user-select: none; transition: transform .18s; }
.zg-pet:hover { transform: scale(1.05); }
.zg-pet canvas { width: 100%; height: 100%; display: block; pointer-events: none; }
.zg-pet .pet-badge { position: absolute; top: 2px; right: 6px; min-width: 18px; height: 18px;
  border-radius: 9px; background: #f59e0b; color: #fff; font-size: 11px; font-weight: 700;
  display: none; align-items: center; justify-content: center; border: 2px solid #fff; }
.zg-pet.unread .pet-badge { display: flex; }
.zg-pet .pet-hint { position: absolute; top: -26px; left: 50%; transform: translateX(-50%);
  background: rgba(15,23,42,.86); color: #fff; font-size: 11.5px; padding: 3px 10px;
  border-radius: 999px; white-space: nowrap; opacity: 0; transition: opacity .18s; pointer-events: none; }
.zg-pet .pet-hint.show { opacity: 1; }

/* 面板 */
.zg-panel { position: fixed; z-index: 99999; width: min(380px, calc(100vw - 16px));
  height: min(540px, calc(100dvh - 16px)); border-radius: 18px; overflow: hidden;
  background: #fff; border: 1px solid var(--zg-border); display: flex; flex-direction: column;
  box-shadow: 0 18px 60px rgba(15, 23, 42, .22); animation: zgo .22s ease; transform-origin: bottom right; }
@keyframes zgo { from { opacity: 0; transform: scale(.86) } }
.zg-panel.closing { animation: zgc .17s ease forwards; }
@keyframes zgc { to { opacity: 0; transform: scale(.86) } }

.hd { display: flex; align-items: center; gap: 10px; padding: 12px 14px; color: #fff;
  background: linear-gradient(120deg, var(--zg-primary), var(--zg-primary-2)); }
.hd-ico { width: 32px; height: 32px; border-radius: 11px; background: rgba(255,255,255,.18);
  display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.hd-ico svg { width: 19px; height: 19px; }

/* 3D 形象状态反馈：idle / thinking（检索思考）/ speaking（语音播报） */
.bot { width: 34px; height: 34px; position: relative; flex-shrink: 0; perspective: 80px; }
.bot .bot-face { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; border-radius: 50%;
  background: #fff; box-shadow: 0 3px 9px rgba(15,23,42,.28); }
.bot .core { position: absolute; inset: 4px; border-radius: 50%;
  background: radial-gradient(circle at 32% 26%, #fff 0%, var(--zg-primary-2) 36%, var(--zg-primary) 80%);
  box-shadow: inset -3px -4px 9px rgba(15,23,42,.32), 0 3px 9px rgba(15,23,42,.28);
  animation: bot-idle 3.2s ease-in-out infinite; }
.bot .orbit { position: absolute; inset: 0; border-radius: 50%;
  border: 2px solid rgba(255,255,255,.55); border-top-color: transparent; opacity: .7; }
.bot.thinking .orbit { animation: bot-spin 1s linear infinite; opacity: 1; }
.bot.thinking .core { animation: bot-think .9s ease-in-out infinite; }
.bot.speaking .core { animation: bot-speak .45s ease-in-out infinite; }
.bot.speaking .orbit { animation: bot-spin 2.4s linear infinite; }
@keyframes bot-spin { to { transform: rotate(360deg) } }
@keyframes bot-idle { 0%, 100% { transform: translateY(0) } 50% { transform: translateY(-1.5px) } }
@keyframes bot-think { 0%, 100% { transform: scale(.94) } 50% { transform: scale(1.05) } }
@keyframes bot-speak { 0%, 100% { transform: scale(.96) } 50% { transform: scale(1.1) } }
.hd-btn.on { background: rgba(255,255,255,.42); box-shadow: inset 0 0 0 2px rgba(255,255,255,.55); }
.hd b { flex: 1; min-width: 0; font-size: 15px; line-height: 1.3; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hd small { display: block; font-size: 11px; font-weight: 400; opacity: .88; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hd-btn { background: rgba(255,255,255,.14); border: none; color: #fff; width: 28px; height: 28px;
  border-radius: 8px; cursor: pointer; font-size: 13px; flex-shrink: 0; }
.hd-btn:hover { background: rgba(255,255,255,.3); }

.log { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 12px;
  background: var(--zg-bg); }
.row { display: flex; gap: 8px; max-width: 92%; min-width: 0; animation: zgu .2s ease; }
@keyframes zgu { from { opacity: 0; transform: translateY(6px) } }
.row.u { align-self: flex-end; flex-direction: row-reverse; }
.who-chip { width: 28px; height: 28px; border-radius: 9px; flex-shrink: 0; font-size: 11px;
  font-weight: 800; display: flex; align-items: center; justify-content: center; }
.row.m .who-chip { background: linear-gradient(145deg, var(--zg-primary), var(--zg-primary-2)); color: #fff; }
.row.u .who-chip { background: #e2e8f0; color: #475569; }
.bub { padding: 9px 13px; border-radius: 13px; font-size: 14px; line-height: 1.7;
  min-width: 0; max-width: 100%; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; }
.row.m .bub { background: #fff; border: 1px solid var(--zg-border); border-top-left-radius: 4px; color: #1f2937; }
.row.u .bub { background: linear-gradient(120deg, var(--zg-primary), var(--zg-primary-2));
  color: #fff; border-top-right-radius: 4px; }
.bub :deep(b) { color: var(--zg-primary); }
.row.u .bub :deep(b) { color: #fff; }
.bub :deep(.sec) { display: block; margin-top: 6px; }
.bub :deep(.sec > b) { color: var(--zg-primary); }
.bub :deep(code) { background: #f1f3f9; border-radius: 5px; padding: 1px 6px; font-size: 13px; overflow-wrap: anywhere; }
.bub.thinking { color: #64748b; display: flex; align-items: center; gap: 3px; }
.bub.thinking i { width: 6px; height: 6px; border-radius: 50%; background: #94a3b8;
  animation: zgd 1s infinite; }
.bub.thinking i:nth-child(2) { animation-delay: .15s } .bub.thinking i:nth-child(3) { animation-delay: .3s }
@keyframes zgd { 50% { opacity: .25; transform: translateY(-3px) } }

.ask-bar { margin: 0 12px 8px; display: flex; align-items: center; gap: 8px; font-size: 13px; color: #64748b; }
.ask-bar .ask-btn { border: 1px solid var(--zg-primary-2); background: var(--zg-primary-soft);
  color: var(--zg-primary); border-radius: 999px; padding: 5px 14px; cursor: pointer; font-size: 13px; }
.ask-bar .ask-btn:hover:not(:disabled) { filter: brightness(0.96); }
.ask-bar .ask-btn:disabled { opacity: .6; cursor: default; }
.ask-bar.asked { color: #15803d; }
.errbar { margin: 0 12px 8px; padding: 8px 12px; border-radius: 10px; font-size: 13px;
  background: #fdeaea; border: 1px solid #fca5a5; color: #b91c1c; display: flex; gap: 8px; align-items: center; }
.errbar button { margin-left: auto; background: #fff; border: 1px solid #fca5a5; color: #b91c1c;
  border-radius: 7px; font-size: 12px; padding: 2px 9px; cursor: pointer; flex-shrink: 0; }
.errbar .dismiss { margin-left: 0; }

/* 场景快捷提问胶囊 */
.chips { display: flex; gap: 6px; padding: 0 12px 8px; overflow-x: auto; }
.chips::-webkit-scrollbar { display: none; }
.chip { flex-shrink: 0; border: 1px solid var(--zg-border); background: var(--zg-primary-soft);
  color: var(--zg-primary); border-radius: 999px; padding: 5px 11px; font-size: 12.5px;
  cursor: pointer; white-space: nowrap; transition: .15s; font-family: inherit; }
.chip:hover { border-color: var(--zg-primary-2); filter: brightness(.97); }

.in-row { display: flex; gap: 8px; padding: 12px 14px 14px; border-top: 1px solid var(--zg-border);
  background: #fff; align-items: flex-end; position: relative; }
.in-row textarea { flex: 1; min-width: 0; resize: none; border-radius: 12px; padding: 10px 13px 26px;
  font-size: 14px; font-family: inherit; line-height: 1.5; max-height: 110px;
  background: var(--zg-bg); border: 1px solid var(--zg-border); outline: none; transition: .18s; }
.in-row textarea:focus { border-color: var(--zg-primary); box-shadow: 0 0 0 3px var(--zg-primary-soft); }
.cnt { position: absolute; right: 74px; bottom: 20px; font-size: 11px; color: #94a3b8; pointer-events: none;
  background: rgba(246, 247, 251, 0.85); padding: 0 4px; border-radius: 4px; }
.cnt.warn { color: #d97706; }
.send { width: 42px; height: 42px; border-radius: 12px; border: none; flex-shrink: 0; cursor: pointer;
  background: linear-gradient(135deg, var(--zg-primary), var(--zg-primary-2)); color: #fff;
  display: flex; align-items: center; justify-content: center; transition: .15s; }
.send:hover { transform: translateY(-2px); }
.send:disabled { opacity: .45; cursor: not-allowed; transform: none; }
.send svg { width: 19px; height: 19px; }

.log::-webkit-scrollbar { width: 6px; }
.log::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 3px; }

@media (max-width: 520px) {
  .zg-pet { width: 88px; height: 88px; }
}
</style>
