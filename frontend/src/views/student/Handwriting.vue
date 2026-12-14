<template>
  <!-- 学生板块·手写笔记智能识别：
       拍照上传 → OpenCV增强+PaddleOCR逐行识别(本地) → LLM规整 → 逐行修正 →
       确认转学习素材；修正差异自动沉淀微调样本 → 一键本地微调 → 越用越准 -->
  <div class="zg-fill-page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">手写笔记智能识别</h2>
        <p class="zg-page-sub">拍照上传手写笔记 → 本地OCR逐行识别 → 人工修正 → 转学习素材，可继续生成PPT与讲解视频</p>
      </div>
      <el-button :icon="Refresh" circle @click="loadAll" />
    </div>

    <el-row class="zg-fill-panels" :gutter="14">
      <!-- ============ 左：上传 + 识别修正工作台 ============ -->
      <el-col :span="16">
        <div class="zg-card">
          <div class="sec-title">① 拍照 / 上传手写笔记</div>
          <div class="up-row">
            <el-input v-model="title" placeholder="笔记标题（如：第3章 数据结构笔记）" style="width:260px" />
            <el-upload :show-file-list="false" accept="image/*" :before-upload="doRecognize" drag
                       class="uploader">
              <el-icon size="26"><UploadFilled /></el-icon>
              <div>拖拽或点击上传手写照片（jpg/png）</div>
              <div class="tip"><ZgIcon name="camera" /> 手机拍照即可：图像增强(去阴影/噪点)与识别全部本地运行</div>
            </el-upload>
          </div>
          <div v-if="recognizing" class="recognizing">
            <el-icon class="is-loading"><Loading /></el-icon> 正在增强图像并逐行识别（PaddleOCR 本地推理）…
          </div>
        </div>

        <!-- 识别结果工作台 -->
        <div class="zg-card" v-if="note">
          <div class="sec-title">
            ② 逐行核对修正
            <el-tag size="small" :type="note.model_source === 'finetuned' ? 'success' : 'info'">
              {{ note.model_source === 'finetuned' ? '当前使用：微调后模型' : '当前使用：官方预训练模型' }}
            </el-tag>
            <el-tag size="small" :type="note.need_review ? 'danger' : 'success'">
              平均置信度 {{ (note.avg_confidence * 100).toFixed(1) }}%
            </el-tag>
          </div>
          <el-alert v-if="note.need_review" type="warning" :closable="false" show-icon style="margin-bottom:10px"
                    title="识别置信度偏低，请重点核对下方标红行；你的每次修正都会自动变成训练样本（越用越准）" />

          <div class="llm" v-if="note.llm_changes?.length">
            <b><ZgIcon name="robot" /> AI规整说明</b>
            <ul><li v-for="(c, i) in note.llm_changes" :key="i">{{ c }}</li></ul>
          </div>

          <!-- 三栏精校：原图区域 ↔ OCR 文本 ↔ KaTeX 实时渲染 -->
          <div class="trio">
            <div class="trio-col origin">
              <div class="col-title">① 原图 / 行区域</div>
              <el-image v-if="note.image_url" :src="note.image_url" class="full-img" fit="contain"
                        :preview-src-list="[note.image_url]" preview-teleported>
                <template #error><div class="full-img placeholder">原图加载失败</div></template>
              </el-image>
              <div v-else class="full-img placeholder">无原图</div>
              <div class="crop-strip">
                <div v-for="(l, i) in note.lines" :key="i" class="crop-thumb"
                     :class="{ active: activeLine === i, low: l.confidence < 0.8 }"
                     @click="activeLine = i">
                  <el-image v-if="l.crop_url" :src="l.crop_url" fit="contain">
                    <template #error>
                      <div class="thumb-err" @click.stop="l.crop_url = l.crop_url + '?r=' + Date.now()">重试</div>
                    </template>
                  </el-image>
                  <span v-else>行{{ i + 1 }}</span>
                </div>
              </div>
            </div>

            <div class="trio-col ocr">
              <div class="col-title">② OCR 识别文本（可编辑）</div>
              <div class="lines">
                <div v-for="(l, i) in note.lines" :key="i" class="line"
                     :class="{ low: l.confidence < 0.8, fixed: l.corrected !== l.text, active: activeLine === i }"
                     @click="activeLine = i">
                  <div class="ln">行{{ i + 1 }}</div>
                  <div class="body">
                    <el-input v-model="l.corrected" size="small" @input="dirty = true" />
                    <div class="cmp">
                      <span class="conf" :class="confCls(l.confidence)">{{ (l.confidence * 100).toFixed(0) }}%</span>
                      <del v-if="l.corrected !== l.text">{{ l.text }}</del>
                      <el-tag v-else size="small" type="success">未修改</el-tag>
                    </div>
                  </div>
                </div>
                <el-empty v-if="!note.lines.length" description="未检测到文字，请重拍（正面、光线均匀）" />
              </div>
            </div>

            <div class="trio-col tex">
              <div class="col-title">③ KaTeX 实时渲染预览</div>
              <div class="tex-box">
                <Katex :text="finalText || '（暂无可渲染文本）'" />
              </div>
              <div class="import-acts">
                <el-button v-if="!isStudent" size="small" type="primary" :loading="importing"
                           @click="importTo('outline')">导入教师备课大纲</el-button>
                <el-button v-else size="small" type="warning" :loading="importing"
                           @click="importTo('weakness')">导入我的错题本</el-button>
              </div>
            </div>
          </div>

          <div class="actions" v-if="note.status === 'pending'">
            <el-button type="primary" :loading="confirming" @click="doConfirm">
              <ZgIcon name="checkc" /> 确认无误，保存为学习素材（{{ changedCount }} 处修正将沉淀为训练样本）
            </el-button>
            <el-button @click="note = null">放弃</el-button>
          </div>
          <el-alert v-else type="success" :closable="false" show-icon
                    :title="`已确认并转为学习素材 #${note.asset_id}，可在下方『已确认笔记』进入备课链路`" />
        </div>

        <!-- 我的笔记列表 -->
        <div class="zg-card" v-if="list.length">
          <div class="sec-title">我的识别记录</div>
          <el-table :data="list" size="small">
            <el-table-column prop="title" label="标题" min-width="140" show-overflow-tooltip />
            <el-table-column label="置信度" width="90">
              <template #default="{ row }">{{ (row.avg_confidence * 100).toFixed(0) }}%</template>
            </el-table-column>
            <el-table-column label="模型" width="110">
              <template #default="{ row }">
                <el-tag size="small" :type="row.model_source === 'finetuned' ? 'success' : 'info'">
                  {{ row.model_source === 'finetuned' ? '微调' : '官方' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="row.status === 'confirmed' ? 'success' : 'warning'">
                  {{ row.status === 'confirmed' ? '已确认' : '待修正' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="created_at" label="时间" width="130" />
            <el-table-column label="操作" width="180">
              <template #default="{ row }">
                <el-button size="small" text type="primary" @click="open(row)">查看</el-button>
                <el-button v-if="row.status === 'confirmed' && row.asset_id && !isStudent" size="small" text type="warning"
                           @click="toAsset(row)">生成PPT/视频</el-button>
                <el-popconfirm v-else title="删除该未确认笔记？" @confirm="del(row.id)">
                  <template #reference><el-button size="small" text type="danger">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-col>

      <!-- ============ 右：模型优化状态面板（数据飞轮可视化） ============ -->
      <el-col :span="8">
        <div class="zg-card">
          <div class="sec-title"><ZgIcon name="mind" /> 手写模型优化状态</div>
          <template v-if="ms">
            <div class="stat">
              <div class="k">当前权重</div>
              <div class="v">
                <el-tag :type="ms.model_source === 'finetuned' ? 'success' : 'info'">
                  {{ ms.model_source === 'finetuned' ? '微调模型（本班数据优化）' : '官方手写预训练模型' }}
                </el-tag>
              </div>
            </div>
            <div class="stat"><div class="k">累计修正样本</div><div class="v">{{ ms.samples_total }} 条</div></div>
            <div class="stat"><div class="k">待训练样本</div><div class="v">{{ ms.samples_pending }} / {{ ms.samples_need }} 条</div></div>
            <el-progress :percentage="Math.min(100, Math.round(ms.samples_pending / ms.samples_need * 100))"
                         :status="ms.finetune_ready ? 'success' : ''" style="margin:8px 0" />
            <div class="stat"><div class="k">我的贡献</div><div class="v">{{ ms.my_samples }} 条修正样本</div></div>

            <el-button v-if="isStudent" type="warning" style="width:100%;margin-top:10px"
                       :disabled="!ms.finetune_ready" :loading="fting" @click="doFinetune">
              <template v-if="ms.finetune_ready"><ZgIcon name="rocket" /> 一键微调手写模型（本地·约几分钟）</template>
              <template v-else>样本积累中（还差 {{ Math.max(0, ms.samples_need - ms.samples_pending) }} 条）</template>
            </el-button>
            <div v-if="!ms.harness_ready" class="harness-tip">
              微调需在服务器 .env 配置 PADDLEOCR_HARNESS（本地克隆 PaddleOCR 训练仓库）。
              未配置不影响识别与样本积累。
            </div>
            <TaskProgress v-if="ftTaskId" :task-id="ftTaskId" @done="onFtDone" />

            <el-divider />
            <div class="flywheel">
              <div class="fw-title">数据飞轮（微调 ≠ 从零训练）</div>
              <div class="fw-step"><ZgIcon name="camera" /> 拍照识别（官方预训练权重）</div>
              <div class="fw-arrow">↓</div>
              <div class="fw-step"><ZgIcon name="write" /> 学生修正错误行 → 自动沉淀标注样本</div>
              <div class="fw-arrow">↓</div>
              <div class="fw-step"><ZgIcon name="wrench" /> 样本达标 → 一键本地微调</div>
              <div class="fw-arrow">↓</div>
              <div class="fw-step"><ZgIcon name="target" /> 新权重热加载，下次识别更准</div>
            </div>
          </template>
          <el-skeleton v-else :rows="5" animated />
        </div>

        <div class="zg-card">
          <div class="sec-title"><ZgIcon name="bulb" /> 使用说明</div>
          <ul class="usage">
            <li>识别全程本地运行，无需联网、无需训练模型</li>
            <li>低置信度行标红，请对照左侧手写子图修正</li>
            <li>确认后的文本成为学习素材，可一键生成PPT+讲解视频（接费曼学习链路）</li>
            <li>只修改错行即可——改对的一行 = 一条高质量训练样本</li>
            <li>拍照建议：正面、光线均匀、单页完整</li>
          </ul>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from'vue-router'
import { ElMessage, ElMessageBox } from'element-plus'
import { UploadFilled, Loading, Refresh } from'@element-plus/icons-vue'
import { hwApi } from'@/api'
import { useUserStore } from'@/stores/user'
import TaskProgress from'@/components/TaskProgress.vue'
import Katex from '@/components/Katex.vue'
import ZgIcon from '@/components/ZgIcon.vue'

const router = useRouter()
const store = useUserStore()
const isStudent = computed(() => store.role ==='student')
const title = ref('')
const note = ref(null)          // 当前识别工作台数据
const list = ref([])
const ms = ref(null)            // 模型状态
const recognizing = ref(false)
const confirming = ref(false)
const dirty = ref(false)
const ftTaskId = ref(0)
const fting = ref(false)
const activeLine = ref(-1)      // 三栏联动的当前行
const importing = ref(false)

/* 上传识别 */
async function doRecognize(file) {
  if (!file.type.startsWith('image/')) return ElMessage.warning('请选择图片文件')
  recognizing.value = true
  try {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('title', title.value || file.name)
    note.value = await hwApi.recognize(fd)
    loadList(); loadModel()
  } catch (e) {
    // 后端 paddleocr 未装时给出指引（拦截器已弹错，这里补安装命令）
    ElMessageBox.alert(
     '请在本机执行：pip install paddleocr paddlepaddle opencv-python（首次运行自动下载官方手写预训练权重，无需训练）',
     '手写识别依赖未安装', { type:'warning' })
  } finally { recognizing.value = false }
  return false   // 阻止 el-upload 默认上传
}

const finalText = computed(() => (note.value?.lines || []).map(l => l.corrected).join('\n'))
const changedCount = computed(() => (note.value?.lines || []).filter(l => l.corrected !== l.text).length)
const confCls = c => c >= 0.9 ?'hi' : c >= 0.8 ?'mid' :'lo'

/* 确认 → 转素材 + 沉淀样本 */
async function doConfirm() {
  confirming.value = true
  try {
    const lines = note.value.lines.map((l, i) => ({ idx: i, corrected: l.corrected })).filter(l => l.corrected)
    const r = await hwApi.confirm(note.value.id, { lines, title: title.value || note.value.title })
    note.value.status ='confirmed'; note.value.asset_id = r.asset_id
    ElMessage.success(`已保存为学习素材；本次新增 ${r.new_finetune_samples} 条训练样本（样本池 ${r.sample_pool}）`)
    loadList(); loadModel()
  } finally { confirming.value = false }
}

async function open(row) { note.value = await hwApi.detail(row.id); activeLine.value = -1 }
async function del(id) { await hwApi.del(id); loadList() }
function toAsset(row) {
  router.push({ path:'/teacher/prepare', query: { asset: row.asset_id } })
}

/* 三栏精校后一键导入：教师→备课大纲；学生→个人错题本 */
async function importTo(target) {
  if (!note.value?.id) return
  importing.value = true
  try {
    const r = await hwApi.importNote(note.value.id, {
      target, text: finalText.value, title: title.value || note.value.title
    })
    if (target === 'outline') {
      ElMessage.success('已转为备课素材，正在进入知识点备课')
      router.push({ path: '/teacher/prepare', query: { asset: r.asset_id } })
    } else {
      ElMessage.success(`已导入个人错题本「${r.title}」，可在薄弱清单继续练习`)
      router.push('/student/weakness')
    }
  } finally { importing.value = false }
}

/* 微调闭环 */
async function doFinetune() {
  fting.value = true
  try {
    const r = await hwApi.finetune()
    ftTaskId.value = r.task_id
    ElMessage.info(`微调任务已入队（消费 ${r.samples} 条样本），可离开页面，进度随时查看`)
  } catch (e) {
    ElMessageBox.alert(e.response?.detail?.msg || e.msg ||'无法启动微调','微调前置条件', { type:'warning' })
  } finally { fting.value = false }
}
function onFtDone() {
  ElMessage.success('微调完成！新模型已热加载，下次识别自动使用（重启也不丢）')
  loadModel()
}

async function loadList() { list.value = await hwApi.list() }
async function loadModel() { ms.value = await hwApi.modelStatus() }
function loadAll() { loadList(); loadModel() }
onMounted(loadAll)
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; }
.sec-title { font-weight: 600; font-size: 14px; margin-bottom: 10px; display: flex; align-items: center; gap: 8px; }
.up-row { display: flex; gap: 14px; align-items: stretch; }
.uploader { flex: 1; }
.uploader :deep(.el-upload-dragger) { padding: 18px; }
.tip { font-size: 14px; color: var(--zg-text-sub); margin-top: 4px; }
.recognizing { margin-top: 10px; font-size: 15px; color: var(--zg-primary); }
.llm { background: #f1f5f9; border-radius: 8px; padding: 8px 12px; font-size: 14px; margin-bottom: 10px; }
.llm ul { margin: 4px 0 0; padding-left: 18px; color: var(--zg-text-sub); }

.lines { max-height: 480px; overflow: auto; }
.line { display: flex; gap: 10px; padding: 8px; border: 1px solid #e2e8f0; border-radius: 8px; margin-bottom: 8px; align-items: center; background: #fff; }
.line.low { border-color: #facc15; background: #fefce8; }
.line.fixed { border-color: #10b981; }
.line.active { border-color: var(--zg-primary); background: #eef2ff; }
.ln { width: 36px; font-size: 14px; color: var(--zg-text-sub); flex-shrink: 0; }
.body { flex: 1; min-width: 0; }
.cmp { margin-top: 4px; font-size: 14px; display: flex; gap: 8px; align-items: center; }
.conf.hi { color: #10b981; } .conf.mid { color: #f59e0b; } .conf.lo { color: #ef4444; }
.conf { font-weight: 600; }
.cmp del { color: #94a3b8; }

/* 三栏精校：原图 ↔ OCR ↔ KaTeX */
.trio { display: grid; grid-template-columns: 1.05fr 1.25fr 1fr; gap: 12px; align-items: start; }
.trio-col { min-width: 0; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 8px; }
.col-title { font-size: 13px; font-weight: 600; color: #475569; margin-bottom: 6px; }
.full-img { width: 100%; height: 190px; border-radius: 8px; background: #fff; border: 1px solid #e2e8f0; }
.full-img.placeholder { display: flex; align-items: center; justify-content: center; color: #cbd5e1; font-size: 13px; }
.crop-strip { display: flex; gap: 6px; overflow: auto; margin-top: 8px; padding-bottom: 4px; }
.crop-thumb { width: 76px; height: 34px; flex: 0 0 auto; border: 2px solid transparent; border-radius: 6px; background: #fff; display: flex; align-items: center; justify-content: center; cursor: pointer; font-size: 12px; color: #94a3b8; overflow: hidden; }
.crop-thumb.active { border-color: var(--zg-primary); box-shadow: 0 0 0 2px var(--zg-primary-soft); }
.crop-thumb.low { border-color: #facc15; background: #fefce8; }
.crop-thumb .thumb-err { font-size: 12px; color: #f59e0b; cursor: pointer; }
.tex-box { min-height: 300px; max-height: 420px; overflow: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; font-size: 14px; line-height: 1.9; overflow-wrap: anywhere; }
.import-acts { margin-top: 10px; }
.actions { margin-top: 12px; display: flex; gap: 10px; }
@media (max-width: 1200px) {
  .trio { grid-template-columns: 1fr; }
}

.stat { display: flex; justify-content: space-between; font-size: 14.5px; padding: 5px 0; }
.stat .k { color: var(--zg-text-sub); }
.stat .v { font-weight: 600; }
.harness-tip { font-size: 14px; color: #94a3b8; margin-top: 8px; line-height: 1.6; }
.flywheel { font-size: 14px; }
.fw-title { font-weight: 600; margin-bottom: 8px; }
.fw-step { background: #eff6ff; border-radius: 6px; padding: 7px 10px; }
.fw-arrow { text-align: center; color: #93c5fd; padding: 2px 0; }
.usage { margin: 0; padding-left: 18px; font-size: 14px; color: var(--zg-text-sub); line-height: 1.9; }
</style>
