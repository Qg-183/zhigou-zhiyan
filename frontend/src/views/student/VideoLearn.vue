<template>
  <!-- 视频学习页：左=视频框+知识点简述，右=笔记面板（文字+当前画面截图）。
       PPT 页目录收进视频下方可展开列表，随播放高亮、点击跳转。 -->
  <div class="zg-fill-page" v-if="lec">
    <div class="head">
      <div class="hd-l">
        <el-button text class="back" @click="goBack">
          <el-icon><ArrowLeft /></el-icon>{{ route.query.from === 'lecture' ? '返回生成页' : '返回' }}
        </el-button>
        <b>{{ lec.ppt_title }}</b>
      </div>
      <el-button v-if="quizId" size="small" type="warning" round plain
                 @click="$router.push(`/student/quiz/${quizId}`)">
        <el-icon style="margin-right:4px"><EditPen /></el-icon>配套习题</el-button>
    </div>

    <div class="zg-fill-panels cols">
      <!-- ============ 左列：视频 + 知识点简述 ============ -->
      <div class="col-l">
        <div class="zg-card vid-card">
          <div v-if="resumeSec" class="resume-bar">
            <span class="rs-txt">上次看到 {{ fmt(resumeSec) }}，可以接着看</span>
            <el-button size="small" type="primary" @click="resumePlay">继续观看</el-button>
            <el-button size="small" text @click="resumeSec = 0">从头开始</el-button>
          </div>
          <VideoPlayer ref="vpEl" :src="lec.video_url" :segments="segBars" @time="sync" />
        </div>

        <!-- 知识点简述（随播放页联动） -->
        <div class="zg-card kp-card">
          <div class="kp-head">
            <span class="kp-tag">知识点 {{ curPage + 1 }}/{{ pages.length }}</span>
            <b class="kp-title">{{ curPpt?.title || '——' }}</b>
            <span class="kp-time">{{ fmt(t) }} / {{ fmt(lec.duration) }}</span>
            <el-button size="small" text class="bm-add" @click="addBookmark">+ 书签</el-button>
          </div>
          <ul class="kp-points">
            <li v-for="(b, i) in (curPpt?.bullets || []).slice(0, 4)" :key="i"
                :class="{ hl: hlIndex === i }">
              <span class="dot"></span>{{ b }}
            </li>
          </ul>
          <p v-if="curLecture?.script_text" class="kp-script">
            <span class="sc-label"><ZgIcon name="mic2" /> 讲解</span>{{ clip(curLecture.script_text, 110) }}
          </p>
          <!-- 难度反馈（Sage）：调掌握度θ，教师端可据此重生成 -->
          <div class="fb-bar" v-if="lec.status === 'ready'">
            <span>这页讲解对你：</span>
            <el-button size="small" round :disabled="fbSent" @click="sendFb('harder')"><ZgIcon name="frown" /> 太难了</el-button>
            <el-button size="small" round :disabled="fbSent" @click="sendFb('easier')"><ZgIcon name="smile" /> 太简单</el-button>
            <el-button size="small" round text :disabled="fbSent" @click="sendFb('ok')"><ZgIcon name="thumb" /> 正好</el-button>
            <span v-if="fbHint" class="fb-hint">{{ fbHint }}</span>
          </div>
          <div v-if="bookmarks.length" class="bms">
            <span class="bms-l">书签</span>
            <button v-for="(b, i) in bookmarks" :key="i" class="bm" @click="jump(b.sec + .1)">
              P{{ b.page }} · {{ b.title || '知识点' }} · {{ fmt(b.sec) }}
              <i @click.stop="delBookmark(i)">×</i>
            </button>
          </div>
          <el-collapse v-if="pages.length > 1" class="toc">
            <el-collapse-item :title="`全部 ${pages.length} 个知识点页`" name="toc">
              <div v-for="(s, i) in storyboard" :key="i" class="titem" :class="{ on: i === curPage }"
                   @click="jump(s.start_sec + .1)">
                <span class="tn">{{ s.page_no }}</span>
                <em>{{ pages[i]?.title }}</em>
                <small>{{ fmt(s.start_sec) }}</small>
              </div>
            </el-collapse-item>
          </el-collapse>
        </div>
      </div>

      <!-- ============ 右列：笔记 ============ -->
      <div class="col-r">
        <div class="zg-card note-card">
          <div class="nc-head">
            <b><ZgIcon name="notebook" /> 学习笔记</b>
            <span class="nc-count">{{ notes.length }} 条</span>
          </div>

          <div class="nc-editor">
            <el-input v-model="draft" type="textarea" :rows="3" resize="none"
                      placeholder="记下这个知识点的理解、疑问…" />
            <div v-if="shotPreview" class="shot-prev">
              <img :src="shotPreview" alt="截图预览" />
              <el-button class="shot-x" circle size="small" text @click="shotPreview = ''"><ZgIcon name="close" /></el-button>
            </div>
            <div class="nc-btns">
              <el-button size="small" @click="grabShot">
                <el-icon style="margin-right:4px"><Scissor /></el-icon>截取当前画面
              </el-button>
              <el-button size="small" type="primary" :loading="saving"
                         :disabled="!draft.trim() && !shotPreview" @click="saveNote">
                保存笔记
              </el-button>
            </div>
            <p class="nc-hint">笔记自动记录当前时间与知识点页，点击笔记可跳回该画面</p>
          </div>

          <el-scrollbar class="nc-list">
            <div v-for="n in notes" :key="n.id" class="nitem">
              <div class="ni-top" @click="jump(n.sec + .1)">
                <span class="ni-time">▶ {{ fmt(n.sec) }}</span>
                <span class="ni-kp">知识点 {{ n.page_no }}</span>
                <span class="ni-date">{{ n.created_at }}</span>
                <el-button class="ni-del" size="small" text type="danger" @click.stop="delNote(n)">删除</el-button>
              </div>
              <p v-if="n.text" class="ni-text">{{ n.text }}</p>
              <img v-if="n.image_url" :src="n.image_url" class="ni-img"
                   @click="jump(n.sec + .1)" alt="视频截图" />
            </div>
            <el-empty v-if="!notes.length" description="还没有笔记，边看边记一条吧" :image-size="64" />
          </el-scrollbar>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from'vue-router'
import { ElMessage } from'element-plus'
import { lectureApi, pptApi, quizApi, sageApi } from'@/api'
import VideoPlayer from'@/components/VideoPlayer.vue'
import ZgIcon from '@/components/ZgIcon.vue'
import { setAiContext } from '@/utils/aiContext'

const route = useRoute()
const router = useRouter()
function goBack() {
  if (route.query.from ==='lecture') router.push('/teacher/lecture')
  else if (window.history.length > 1) router.back()
  else router.push('/student')
}
const lec = ref(null); const pages = ref([]); const vpEl = ref(null)
const t = ref(0); const curPage = ref(0)
const quizId = ref(0)
const notes = ref([])
const draft = ref(''); const shotPreview = ref(''); const saving = ref(false)
const fbSent = ref(false); const fbHint = ref('')
watch(curPage, () => { fbSent.value = false; fbHint.value ='' })

/* ---------- 断点续播 + 知识点书签（本地记忆，不改后端契约） ---------- */
const RESUME_KEY = `zg_learn_${route.params.lid}`
const BM_KEY = `zg_bm_${route.params.lid}`
const resumeSec = ref(0)
const bookmarks = ref([])
let lastSaveAt = 0, lastCtxAt = 0

function loadResume() {
  try {
    const d = JSON.parse(localStorage.getItem(RESUME_KEY) || 'null')
    const total = lec.value?.duration || 0
    if (d?.sec > 5 && (!total || d.sec < total - 15)) resumeSec.value = Math.floor(d.sec)
  } catch { /* ignore */ }
}
function saveResume(sec) {
  if (!lec.value || !sec) return
  try {
    localStorage.setItem(RESUME_KEY, JSON.stringify({
      sec: Math.floor(sec), page: curPage.value + 1, ts: Date.now() }))
  } catch { /* ignore */ }
}
function resumePlay() { const s = resumeSec.value; resumeSec.value = 0; jump(s + .1) }

function loadBookmarks() {
  try { bookmarks.value = JSON.parse(localStorage.getItem(BM_KEY) || '[]') } catch { bookmarks.value = [] }
}
function persistBookmarks() {
  try { localStorage.setItem(BM_KEY, JSON.stringify(bookmarks.value)) } catch { /* ignore */ }
}
function addBookmark() {
  const sec = Math.floor(t.value)
  if (bookmarks.value.some(b => Math.abs(b.sec - sec) < 3)) return ElMessage.info('这一处已经加过书签了')
  bookmarks.value.push({ sec, page: curPage.value + 1, title: curPpt.value?.title || '' })
  persistBookmarks()
  ElMessage.success('已加入书签，可随时点回该画面')
}
function delBookmark(i) { bookmarks.value.splice(i, 1); persistBookmarks() }

/* 把"学生正在看的视频/页/时间戳"同步给 AI 助手 */
function updateAi(sec) {
  const now = Date.now()
  if (now - lastCtxAt < 4000) return
  lastCtxAt = now
  setAiContext({ path: route.path, title: lec.value?.ppt_title || '视频学习',
    detail: `学生正在观看第 ${curPage.value + 1}/${pages.value.length} 页「${curPpt.value?.title || ''}」，播放到 ${fmt(sec)}` })
}
async function sendFb(kind) {
  if (kind ==='ok') { fbSent.value = true; fbHint.value ='收到，继续加油 '; return }
  try {
    const d = await sageApi.feedback({
      lecture_id: +route.params.lid, page_no: curPage.value + 1, kind })
    fbSent.value = true
    fbHint.value = d.hint ||'反馈已记录'
  } catch (e) {}
}

const storyboard = computed(() => lec.value?.storyboard || [])
const segBars = computed(() => storyboard.value.map(s => ({
  start: s.start_sec, end: s.end_sec, label: `第${s.page_no}页` })))
const curLecture = computed(() => lec.value?.pages?.[curPage.value])
const curPpt = computed(() => pages.value[curPage.value])
const hlIndex = computed(() => {
  const h = curLecture.value?.highlight
  if (!h || h ==='title') return -1
  return parseInt(h.slice(1)) - 1
})

onMounted(async () => {
  lec.value = await lectureApi.get(route.params.lid)
  const p = await pptApi.get(lec.value.ppt_id)
  pages.value = p.pages
  const qs = await quizApi.list().catch(() => [])
  quizId.value = (qs.find(q => q.ppt_id === lec.value.ppt_id) || {}).id || 0
  loadNotes()
  loadResume()
  loadBookmarks()
  updateAi(0)
})
onBeforeUnmount(() => saveResume(t.value))

async function loadNotes() {
  try { notes.value = await lectureApi.notes(route.params.lid) } catch { notes.value = [] }
}

/* 抓当前视频帧：调用播放器组件的 snapshot（同源视频，canvas 可用） */
function grabShot() {
  const u = vpEl.value?.snapshot?.()
  if (!u) return ElMessage.warning('视频还没加载好，稍等再截')
  shotPreview.value = u
  ElMessage.success('已截取当前画面')
}

async function saveNote() {
  saving.value = true
  try {
    const fd = new FormData()
    fd.append('text', draft.value.trim())
    fd.append('sec', String(Math.floor(t.value)))
    fd.append('page_no', String(curPage.value + 1))
    if (shotPreview.value) fd.append('image', dataUrlToFile(shotPreview.value,'shot.jpg'))
    await lectureApi.addNote(route.params.lid, fd)
    draft.value =''; shotPreview.value =''
    await loadNotes()
    ElMessage.success('笔记已保存')
  } finally { saving.value = false }
}
function dataUrlToFile(u, name) {
  const [h, b64] = u.split(','); const bin = atob(b64)
  const arr = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i)
  return new File([arr], name, { type: h.includes('png') ?'image/png' :'image/jpeg' })
}

async function delNote(n) {
  await lectureApi.delNote(n.id); loadNotes()
}

function sync(sec) {
  t.value = sec
  const sb = storyboard.value
  for (let i = sb.length - 1; i >= 0; i--) {
    if (sec >= sb[i].start_sec) { curPage.value = i; break }
  }
  // 断点记忆（5s 节流）+ AI 上下文同步
  if (Date.now() - lastSaveAt > 5000) { lastSaveAt = Date.now(); saveResume(sec) }
  updateAi(sec)
}
function jump(sec) { vpEl.value?.seek(sec) }
const fmt = s => `${Math.floor((s || 0) / 60)}:${String(Math.floor((s || 0) % 60)).padStart(2,'0')}`
const clip = (x, n) => (x ||'').length > n ? x.slice(0, n) +'…' : x
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.hd-l { display: flex; align-items: center; gap: 12px; font-size: 19px; font-weight: 800; color: var(--zg-text); }
.back { font-size: 14px; color: var(--zg-text-sub); }

.cols { display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 16px; }
.col-l > .zg-card + .zg-card { margin-top: 14px; }

/* 知识点简述卡 */
.kp-head { display: flex; align-items: center; gap: 12px; }
.kp-tag { font-size: 12.5px; font-weight: 700; color: var(--zg-primary);
  background: var(--zg-primary-soft); padding: 3px 10px; border-radius: 999px; flex-shrink: 0; }
.kp-title { font-size: 18px; color: var(--zg-text); }
.kp-time { margin-left: auto; font-size: 13.5px; color: #94a3b8; font-family: monospace; }
.kp-points { list-style: none; margin: 14px 0 0; padding: 0; }
.kp-points li { display: flex; gap: 10px; align-items: baseline; font-size: 15px;
  color: #33415c; padding: 5px 10px; border-radius: 8px; }
.kp-points .dot { width: 7px; height: 7px; border-radius: 50%; background: #cbd5e1; flex-shrink: 0; position: relative; top: -2px; }
.kp-points li.hl { background: var(--zg-primary-soft); color: var(--zg-primary); font-weight: 700; }
.kp-points li.hl .dot { background: var(--zg-primary); }
.fb-bar { display: flex; align-items: center; gap: 8px; margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--zg-border); font-size: 13.5px; color: #64748b; }
.fb-hint { color: #15803d; font-size: 13px; }
.resume-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 10px;
  padding: 8px 12px; background: var(--zg-primary-soft); border-radius: 10px;
  font-size: 13.5px; color: var(--zg-primary); }
.rs-txt { flex: 1; min-width: 0; }
.bm-add { color: var(--zg-primary); }
.bms { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 10px;
  padding-top: 10px; border-top: 1px dashed var(--zg-border); }
.bms-l { font-size: 12.5px; color: #94a3b8; }
.bm { border: 1px solid var(--zg-border); background: #fff; border-radius: 999px;
  padding: 3px 10px; font-size: 12.5px; color: #475569; cursor: pointer; transition: .15s; }
.bm:hover { border-color: var(--zg-primary-2); color: var(--zg-primary); }
.bm i { font-style: normal; margin-left: 4px; color: #cbd5e1; }
.bm i:hover { color: #ef4444; }
.kp-script { margin: 12px 0 0; font-size: 14px; line-height: 1.8; color: #475569;
  background: #f6f8fc; border-radius: 10px; padding: 11px 14px; }
.sc-label { margin-right: 8px; }
.toc { margin-top: 10px; border: none; }
.toc :deep(.el-collapse-item__header) { font-size: 14px; color: var(--zg-text-sub); height: 40px; border: none; }
.titem { display: flex; align-items: center; gap: 10px; font-size: 14.5px; padding: 7px 10px;
  border-radius: 8px; cursor: pointer; color: #475569; }
.titem:hover { background: #f4f6fb; }
.titem.on { background: var(--zg-primary-soft); color: var(--zg-primary); font-weight: 600; }
.tn { width: 22px; height: 22px; border-radius: 50%; background: #e2e8f0; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center; font-size: 12.5px; }
.titem.on .tn { background: var(--zg-primary); color: #fff; }
.titem em { flex: 1; font-style: normal; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.titem small { color: #94a3b8; font-family: monospace; }

/* 笔记卡 */
.note-card { position: sticky; top: 0; display: flex; flex-direction: column; }
.nc-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.nc-head b { font-size: 17px; }
.nc-count { font-size: 13px; color: var(--zg-text-sub); }
.nc-editor :deep(.el-textarea__inner) { border-radius: 12px; font-size: 14.5px; }
.shot-prev { position: relative; margin-top: 10px; }
.shot-prev img { width: 100%; border-radius: 10px; border: 1px solid var(--zg-border); display: block; }
.shot-x { position: absolute; top: 6px; right: 6px; background: rgba(255,255,255,.9) !important; }
.nc-btns { display: flex; gap: 10px; margin-top: 10px; }
.nc-hint { margin: 8px 0 0; font-size: 12.5px; color: #94a3b8; }
.nc-list { margin-top: 14px; max-height: calc(100vh - 330px); }
.nitem { border: 1px solid var(--zg-border); border-radius: 12px; padding: 10px 12px; margin-bottom: 10px;
  transition: border-color .15s; }
.nitem:hover { border-color: var(--zg-primary-2); }
.ni-top { display: flex; align-items: center; gap: 10px; cursor: pointer; }
.ni-time { font-size: 13px; font-weight: 700; color: var(--zg-primary); font-family: monospace; }
.ni-kp { font-size: 12px; color: var(--zg-text-sub); background: #f1f3f9; padding: 1px 8px; border-radius: 6px; }
.ni-date { font-size: 12px; color: #b6c0d0; margin-left: auto; }
.ni-del { opacity: 0; transition: .15s; }
.nitem:hover .ni-del { opacity: 1; }
.ni-text { margin: 8px 0 0; font-size: 14.5px; color: #33415c; white-space: pre-wrap; line-height: 1.65; }
.ni-img { margin-top: 8px; width: 100%; border-radius: 9px; cursor: pointer; border: 1px solid var(--zg-border); }

@media (max-width: 1100px) { .cols { grid-template-columns: 1fr; } .note-card { position: static; } }
</style>
