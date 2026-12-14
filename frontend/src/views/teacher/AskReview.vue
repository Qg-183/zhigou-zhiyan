<template>
  <!-- 答疑审核：学生上报的不懂问题 → 通过(自动生成专属视频)/驳回 → 已生成列表 -->
  <div>
    <div class="head">
      <div>
        <h2 class="zg-page-title">答疑审核</h2>
        <p class="zg-page-sub">学生没听懂的知识点申请 · 通过后系统自动生成"答疑·xxx"专属讲解视频（约2分钟）</p>
      </div>
      <el-radio-group v-model="tab" size="small" @change="load">
        <el-radio-button value="">全部</el-radio-button>
        <el-radio-button value="pending">待处理 <b v-if="pendingN" class="dotn">{{ pendingN }}</b></el-radio-button>
        <el-radio-button value="done">已生成</el-radio-button>
      </el-radio-group>
    </div>

    <el-empty v-if="!rows.length && !busy" description="没有待处理的答疑申请" />
    <div v-for="a in rows" :key="a.id" class="zg-card item" :class="a.status">
      <div class="ih">
        <el-tag size="small" :type="stTag(a.status)">{{ stName(a.status) }}</el-tag>
        <b class="qq">{{ a.question }}</b>
      </div>
      <div class="meta">
        <span><ZgIcon name="student" /> {{ a.student }}<template v-if="a.class_name"> · {{ a.class_name }}</template></span>
        <span>{{ srcName[a.source] || a.source }}</span>
        <span>{{ a.created_at }}</span>
        <span v-if="a.video_ready">时长 {{ a.duration }}min</span>
      </div>
      <p v-if="a.status === 'rejected' && a.note" class="note">驳回说明：{{ a.note }}</p>
      <div class="acts">
        <template v-if="a.status === 'pending'">
          <el-button size="small" type="primary" :loading="busyId === a.id" @click="accept(a)"><ZgIcon name="checkc" /> 通过并生成讲解视频</el-button>
          <el-button size="small" @click="openReject(a)"><ZgIcon name="close" /> 驳回</el-button>
        </template>
        <template v-else-if="a.status === 'accepted'">
          <el-button size="small" disabled><ZgIcon name="wait" /> 视频生成中…</el-button>
          <el-button size="small" text @click="load">刷新</el-button>
        </template>
        <template v-else-if="a.status === 'done'">
          <el-button size="small" text type="primary" @click="$router.push(`/student/learn/${a.lecture_id}`)">▶ 查看视频</el-button>
        </template>
        <span style="flex:1"></span>
        <el-popconfirm title="删除该申请及生成的专属视频？" width="220" @confirm="del(a.id)">
          <template #reference><el-button size="small" text type="danger">删除</el-button></template>
        </el-popconfirm>
      </div>
    </div>

    <el-dialog v-model="rejDlg" title="驳回原因（学生会看到）" width="420px">
      <el-input v-model="rejNote" type="textarea" :rows="3" maxlength="200" show-word-limit
                placeholder="例如：该问题超纲 / 建议先看第X页讲解 / 描述不清请重新提交" />
      <template #footer>
        <el-button @click="rejDlg = false">取消</el-button>
        <el-button type="danger" @click="doReject">确认驳回</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from'element-plus'
import { askApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'

const rows = ref([]), tab = ref(''), busyId = ref(0)
const rejDlg = ref(false), rejNote = ref(''), rejId = ref(0)
const pendingN = computed(() => rows.value.filter(r => r.status ==='pending').length)
const stName = s => ({ pending:'待处理', accepted:'生成中', rejected:'已驳回', done:'已生成' }[s] || s)
const stTag = s => ({ pending:'warning', accepted:'info', rejected:'', done:'success' }[s] ||'')
const srcName = { manual:'主动提问', assistant:'AI助手转提问', weakness:'薄弱清单提问' }
let timer = null

async function load() { rows.value = await askApi.list(tab.value ? { status: tab.value } : {}) }
onMounted(async () => {
  await load()
  timer = setInterval(() => {
    if (rows.value.some(r => r.status ==='accepted')) load()
  }, 15000)
})
onBeforeUnmount(() => clearInterval(timer))

async function accept(a) {
  busyId.value = a.id
  try {
    await askApi.accept(a.id)
    ElMessage.success('已通过，专属讲解视频生成中（约2-4分钟）')
    await load()
  } finally { busyId.value = 0 }
}
function openReject(a) { rejId.value = a.id; rejNote.value =''; rejDlg.value = true }
async function doReject() {
  await askApi.reject(rejId.value, { note: rejNote.value })
  rejDlg.value = false
  ElMessage.success('已驳回')
  load()
}
async function del(id) { await askApi.del(id); ElMessage.success('已删除'); load() }
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.dotn { color: #ef4444; margin-left: 3px; }
.item { margin-bottom: 12px; border-left: 4px solid transparent; }
.item.pending { border-left-color: #f59e0b; }
.item.done { border-left-color: #22c55e; }
.ih { display: flex; align-items: baseline; gap: 10px; }
.qq { font-size: 15.5px; color: #1e293b; }
.meta { display: flex; gap: 18px; font-size: 13px; color: #94a3b8; margin: 8px 0; }
.note { font-size: 13.5px; color: #64748b; background: #f5f8ff; border-radius: 8px; padding: 6px 10px; }
.acts { display: flex; gap: 8px; align-items: center; margin-top: 6px; }
</style>
