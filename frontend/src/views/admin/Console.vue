<template>
  <!-- 页面14 管理员后台：用户权限 / 学科模板 / 资源审核 / 模型参数 / 存储监控 -->
  <div class="zg-fill-page">
    <h2 class="zg-page-title">平台管理后台</h2>
    <p class="zg-page-sub">用户 · 模板 · 审核 · 模型配置（在线API/全离线本地一键切换） · 存储</p>

    <el-tabs v-model="tab" type="border-card">
      <!-- 用户权限 -->
      <el-tab-pane name="users"><template #label><ZgIcon name="users" /> 用户与权限</template>
        <el-table :data="users" size="small">
          <el-table-column prop="id" label="ID" width="60" />
          <el-table-column prop="username" label="账号" width="140" />
          <el-table-column prop="display_name" label="姓名" width="120" />
          <el-table-column prop="class_name" label="班级" width="130" />
          <el-table-column label="角色" width="150">
            <template #default="{ row }">
              <el-select v-model="row.role" size="small" @change="setRole(row)">
                <el-option label="教师" value="teacher" />
                <el-option label="学生" value="student" />
                <el-option label="管理员" value="admin" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="注册" width="110" />
          <el-table-column label="操作" width="80">
            <template #default="{ row }">
              <el-popconfirm v-if="row.role !== 'admin'" title="删除该用户？" @confirm="delUser(row.id)">
                <template #reference><el-button size="small" text type="danger">删除</el-button></template>
              </el-popconfirm>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 学科PPT模板 -->
      <el-tab-pane name="tpl"><template #label><ZgIcon name="palette" /> 学科PPT模板</template>
        <el-upload :auto-upload="false" :on-change="upTpl" accept=".pptx" :show-file-list="false">
          <el-button type="primary">上传 .pptx 学科模板</el-button>
        </el-upload>
        <div style="margin:8px 0">适用学科：<el-radio-group v-model="tplSubject" size="small">
          <el-radio-button value="cs">计算机</el-radio-button><el-radio-button value="math">数学</el-radio-button>
          <el-radio-button value="physics">物理</el-radio-button><el-radio-button value="chemistry">化学</el-radio-button>
        </el-radio-group></div>
        <el-table :data="templates" size="small">
          <el-table-column prop="name" label="模板文件" />
          <el-table-column label="操作" width="100">
            <template #default="{ row }"><el-button size="small" text type="primary" @click="openTpl(row)">下载</el-button></template>
          </el-table-column>
        </el-table>
        <p style="font-size: 14px;color:#94a3b8">内置 cs/math/physics/chemistry 四套深蓝科技风模板由 python-pptx 渲染；上传模板作为母版扩展。</p>
      </el-tab-pane>

      <!-- 资源审核 -->
      <el-tab-pane name="audit"><template #label><ZgIcon name="box" /> 资源审核</template>
        <el-table :data="resources" size="small">
          <el-table-column label="类型" width="110">
            <template #default="{ row }">
              <el-tag size="small">{{ RES_NAMES[row.res_type] || row.res_type }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="name" label="名称" min-width="200" show-overflow-tooltip />
          <el-table-column prop="owner" label="归属" width="100" />
          <el-table-column label="审核" width="120">
            <template #default="{ row }">
              <el-tag size="small" :type="{ approved: 'success', pending: 'warning', rejected: 'danger' }[row.audit_status]">
                {{ { approved: '通过', pending: '待审', rejected: '驳回' }[row.audit_status] }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="160">
            <template #default="{ row }">
              <el-button size="small" text type="success" @click="audit(row, 'approved')">通过</el-button>
              <el-button size="small" text type="danger" @click="audit(row, 'rejected')">驳回</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 模型参数配置 -->
      <el-tab-pane name="model"><template #label><ZgIcon name="gear" /> 模型参数配置</template>
        <el-alert :title="`当前运行形态：${cfg.RUNTIME_MODE === 'offline' ? '全离线本地模式（零外部API）' : '在线API模式'}`"
                  :type="cfg.RUNTIME_MODE === 'offline' ? 'success' : 'info'" :closable="false" style="margin-bottom:14px" />
        <el-form label-width="220px" size="default" style="max-width:640px">
          <el-form-item label="大模型 Provider">
            <el-radio-group v-model="cfg.LLM_PROVIDER">
              <el-radio-button value="deepseek">DeepSeek(在线)</el-radio-button>
              <el-radio-button value="qwen">通义千问</el-radio-button>
              <el-radio-button value="kimi">Kimi</el-radio-button>
              <el-radio-button value="ollama">Ollama(本地离线)</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="cfg.LLM_PROVIDER !== 'ollama'" label="LLM API Key">
            <el-input v-model="cfg.LLM_API_KEY" :placeholder="cfg.LLM_API_KEY_SET ? '已配置（留空不修改）' : 'sk-…'" show-password />
          </el-form-item>
          <el-form-item v-else label="Ollama 本地模型"><el-input v-model="cfg.OLLAMA_MODEL" placeholder="qwen2.5:7b" /></el-form-item>
          <el-form-item label="TTS 模式">
            <el-radio-group v-model="cfg.TTS_MODE">
              <el-radio-button value="edge">EdgeTTS(在线免费)</el-radio-button>
              <el-radio-button value="cosy">CosyTTS(本地离线)</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="Whisper 模型档位">
            <el-select v-model="cfg.WHISPER_MODEL_SIZE" style="width:200px">
              <el-option v-for="m in ['tiny','base','small','medium','large-v3']" :key="m" :label="m" :value="m" />
            </el-select>
          </el-form-item>
          <el-form-item label="Embedding 模式">
            <el-select v-model="cfg.EMBED_MODE" style="width:200px">
              <el-option label="硅基流动(在线)" value="siliconflow" />
              <el-option label="Ollama(本地)" value="ollama" />
              <el-option label="哈希伪向量(零依赖)" value="hash" />
            </el-select>
          </el-form-item>
          <el-form-item label="OCR低置信度阈值">
            <el-slider v-model="cfg.OCR_CONF_THRESHOLD" :min="0.5" :max="0.95" :step="0.05" show-input style="width:320px" />
          </el-form-item>
          <el-form-item label="可选配图API">
            <el-select v-model="cfg.IMAGE_API" style="width:200px">
              <el-option label="关闭(仅保留配图建议)" value="none" />
              <el-option label="Pexels" value="pexels" />
            </el-select>
          </el-form-item>
          <el-button type="primary" :loading="busy" @click="saveCfg">保存并热生效</el-button>
        </el-form>
      </el-tab-pane>

      <!-- 存储监控 -->
      <el-tab-pane name="store"><template #label><ZgIcon name="save" /> 存储监控</template>
        <el-row :gutter="16">
          <el-col :span="12">
            <div ref="pieEl" style="height:300px"></div>
          </el-col>
          <el-col :span="12">
            <div class="stat-grid" style="grid-template-columns:1fr 1fr">
              <div class="stat-card"><div class="num">{{ gb(stats.disk_bytes) }}</div><div class="label">本地对象目录占用</div></div>
              <div class="stat-card alt"><div class="num">{{ stats.chroma?.count || 0 }}</div><div class="label">Chroma 向量条目</div></div>
              <div class="stat-card ok"><div class="num">{{ (stats.by_type || []).reduce((a, b) => a + b.count, 0) }}</div><div class="label">资源总数</div></div>
              <div class="stat-card warn"><div class="num">{{ pendingCount }}</div><div class="label">待审核资源</div></div>
            </div>
          </el-col>
        </el-row>
      </el-tab-pane>

      <!-- 模块4升级：片段缓存管理（命中率/体积/Top片段/清理） -->
      <el-tab-pane name="segcache"><template #label><ZgIcon name="layers" /> 片段缓存管理</template>
        <div class="stat-grid" style="grid-template-columns:repeat(4,1fr);margin-bottom:12px">
          <div class="stat-card"><div class="num">{{ segStats.segment_count ?? 0 }}</div><div class="label">缓存片段数</div></div>
          <div class="stat-card ok"><div class="num">{{ ((segStats.hit_rate || 0) * 100).toFixed(1) }}%</div><div class="label">命中率</div></div>
          <div class="stat-card alt"><div class="num">{{ (segStats.saved_ms / 60000 || 0).toFixed(1) }}min</div><div class="label">累计节省渲染</div></div>
          <div class="stat-card warn"><div class="num">{{ gb(segStats.disk_bytes || 0) }}</div><div class="label">缓存占用体积</div></div>
        </div>
        <el-table :data="segStats.top_segments || []" size="small" max-height="420">
          <el-table-column prop="segment_key" label="片段Key" width="180">
            <template #default="{ row }"><code style="font-size: 13px">{{ row.segment_key.slice(0, 16) }}…</code></template>
          </el-table-column>
          <el-table-column label="来源" width="110">
            <template #default="{ row }">PPT{{ row.ppt_id }} 第{{ row.page_no }}页</template>
          </el-table-column>
          <el-table-column prop="page_role" label="角色" width="90" />
          <el-table-column prop="render_mode" label="渲染" width="80" />
          <el-table-column label="时长" width="80">
            <template #default="{ row }">{{ row.duration_sec }}s</template>
          </el-table-column>
          <el-table-column label="体积" width="90">
            <template #default="{ row }">{{ gb(row.file_bytes) }}</template>
          </el-table-column>
          <el-table-column prop="hit_count" label="命中次数" width="90" sortable />
          <el-table-column label="操作" width="100">
            <template #default="{ row }">
              <el-popconfirm title="删除该片段缓存（含磁盘文件），确认？" width="230"
                             @confirm="dropSeg(row.segment_key)">
                <template #reference>
                  <el-button size="small" text type="danger">清理</el-button>
                </template>
              </el-popconfirm>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-if="!(segStats.top_segments || []).length" description="暂无缓存片段（生成讲解视频后自动沉淀）" :image-size="60" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, nextTick, watch } from 'vue'
import * as echarts from'echarts'
import { ElMessage } from'element-plus'
import { adminApi, resourceApi, lessonApi } from'@/api'
import { themeVars } from '@/utils/theme'
import ZgIcon from '@/components/ZgIcon.vue'
import { openSingleWindow } from '@/utils/singleWindow'

const tab = ref('users')
const RES_NAMES = { video:'授课视频', pptx:'PPT文件', lecture_video:'讲解视频', quiz:'习题',
  weakness:'知识清单', work:'学生作品', audio:'音频', image:'图片', outline:'大纲/素材',
  handwriting:'手写素材', text:'文本素材', doc:'文档' }
const users = ref([]); const templates = ref([]); const resources = ref([])
const cfg = reactive({}); const busy = ref(false)
const tplSubject = ref('cs')
const stats = ref({}); const pieEl = ref(null)
const segStats = ref({})   // 模块4升级：片段缓存全局统计
const pendingCount = computed(() => resources.value.filter(r => r.audit_status ==='pending').length)

onMounted(async () => {
  users.value = await adminApi.users()
  templates.value = await adminApi.templates()
  resources.value = await resourceApi.list({})
  Object.assign(cfg, await adminApi.getConfig())
  stats.value = await resourceApi.stats()
  if (tab.value ==='store') drawPie()
})
watch(tab, async v => {
  if (v ==='store') nextTick(drawPie)
  if (v ==='segcache') await loadSegStats()   // 切到页签才拉，避免无谓请求
})
async function loadSegStats() {
  try { segStats.value = await lessonApi.cacheStats() }
  catch (e) { ElMessage.error('片段缓存统计加载失败：' + (e?.message ||'服务异常')) }
}
async function dropSeg(key) {
  try {
    await lessonApi.dropSegment(key)
    ElMessage.success('已删除片段缓存（库记录+磁盘目录）')
    await loadSegStats()
  } catch (e) { ElMessage.error('清理失败：' + (e?.message ||'服务异常')) }
}

function drawPie() {
  if (!pieEl.value) return
  const v = themeVars()
  const palette = [v.chart1, v.chart2, '#22c55e', '#f59e0b', '#ec4899', '#0ea5e9', '#a78bfa', '#94a3b8']
  const chart = echarts.init(pieEl.value)
  chart.setOption({
    color: palette,
    title: { text:'各类资源占用', left:'center', textStyle: { fontSize: 16, color: v.text } },
    tooltip: { formatter: p => `${p.name}: ${(p.value / 1048576).toFixed(1)}M` },
    series: [{ type:'pie', radius: ['42%','68%'],
      data: (stats.value.by_type || []).map(x => ({ name: x.type, value: x.bytes })),
      label: { formatter:'{b}\n{d}%', color: v.textSub },
      itemStyle: { borderColor:'#fff', borderWidth: 2 },
      animationDuration: 560, animationEasing: 'cubicOut' }]
  })
}

async function setRole(u) { await adminApi.setRole(u.id, { role: u.role }); ElMessage.success('权限已更新') }
async function delUser(id) { await adminApi.delUser(id); users.value = await adminApi.users() }
async function audit(r, status) { await adminApi.audit(r.id, { status }); r.audit_status = status; ElMessage.success('已' + (status ==='approved' ?'通过' :'驳回')) }
async function upTpl(file) {
  const fd = new FormData(); fd.append('file', file.raw); fd.append('subject', tplSubject.value)
  await adminApi.uploadTemplate(fd)
  templates.value = await adminApi.templates()
  ElMessage.success('模板已上传')
}
async function saveCfg() {
  busy.value = true
  try { await adminApi.saveConfig({ ...cfg }); ElMessage.success('模型参数已热更新') }
  finally { busy.value = false }
}
const gb = b => b > 1073741824 ? (b / 1073741824).toFixed(2) +'G' : (b / 1048576).toFixed(1) +'M'
const openTpl = r => openSingleWindow(r.url)
</script>
