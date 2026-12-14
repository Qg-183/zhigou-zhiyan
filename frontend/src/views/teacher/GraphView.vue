<template>
  <!-- 知识图谱（Luna）：AI 全自动构图 · 教师只审阅微调 · 一键同步给学生 -->
  <div class="zg-fill-page graph-page">
    <div class="head">
      <div>
        <h2 class="zg-page-title">
          {{ isT ? '知识图谱 · Luna 规划引擎' : '课程知识图谱' }}
        </h2>
        <p class="zg-page-sub">
          {{ isT
            ? 'AI 全自动完成构图与连线 · 教师只需审阅微调并一键同步给学生'
            : '教师已同步的正式知识网络 · 按你的掌握度着色并推荐下一步学习节点' }}
        </p>
      </div>
      <div class="actions">
        <el-input
          v-model="searchKw"
          size="small"
          placeholder="搜索知识点..."
          clearable
          style="width: 150px"
          @input="render"
        />
        <el-select v-if="isT" v-model="subject" size="small" style="width:140px" @change="onSubject">
          <el-option v-for="c in courses" :key="c.id" :label="c.name" :value="c.name" />
        </el-select>
        <span v-else class="subj-label">{{ subject }}</span>
        <el-select v-if="isT" v-model="colorMode" size="small" style="width:110px" @change="render">
          <el-option
            v-for="op in colorOptions"
            :key="op.value"
            :label="op.label"
            :value="op.value"
          />
        </el-select>
        <template v-if="isT">
          <el-button size="small" type="warning" plain @click="reviewDrawer = true">
            修改工作台
            <span v-if="suspiciousCount" class="btn-count">{{ suspiciousCount }}</span>
          </el-button>
          <el-button size="small" type="primary" plain :loading="busy" @click="build">
            <ZgIcon name="refresh" /> {{ busy ? '生成中...' : 'AI 一键自动建图' }}
          </el-button>
          <el-button size="small" type="success" @click="openSync">同步给学生</el-button>
        </template>
      </div>
    </div>

    <!-- 状态条 -->
    <div class="statline">
      <div class="stat-chips">
        <span class="chip">节点 <b>{{ stats.nodes || 0 }}</b></span>
        <span class="chip">关系 <b>{{ stats.edges || 0 }}</b></span>
        <span class="chip">先修 <b>{{ stats.prereq || 0 }}</b></span>
        <template v-if="isT">
          <span class="chip" :class="{ 'chip-ok': connectivity === 100, 'chip-warn': connectivity < 100 }">
            连通率 {{ connectivity }}%（{{ stats.isolated || 0 }} 孤立节点）
          </span>
          <span v-if="syncInfo.has_unpublished_changes" class="chip chip-warn">
            待同步修改
          </span>
          <span v-else-if="syncInfo.latest_version" class="chip chip-ok">
            已与学生端同步 v{{ syncInfo.latest_version }} · {{ syncInfo.last_synced_at }}
          </span>
          <span v-if="mastery.students" class="chip chip-heat"
                :title="`共 ${mastery.students} 名学生，已测评 ${mastery.tested_students} 人`">
            学情覆盖 {{ Object.keys(mastery.nodes || {}).length }}/{{ stats.nodes || 0 }} 节点 ·
            已测评 {{ mastery.tested_students }}/{{ mastery.students }} 人
          </span>
        </template>
        <template v-else-if="syncInfo.version">
          <span class="chip chip-ok">教师同步版本 v{{ syncInfo.version }} · {{ syncInfo.published_at }}</span>
          <span v-if="syncInfo.sync_note" class="chip">说明：{{ syncInfo.sync_note }}</span>
        </template>
      </div>
      <div class="legend">
        <template v-if="isT">
          <span><i class="lg" style="border-color:#6366f1"></i>先修</span>
          <span><i class="lg" style="border-color:#94a3b8"></i>关联</span>
          <span><i class="lg" style="border-color:#f59e0b"></i>延伸</span>
          <span><i class="lg" style="border-color:#f59e0b;border-style:dashed"></i>低置信/待审</span>
          <span><i class="lg" style="border-color:#0ea5e9"></i>算法补全</span>
          <span class="sep">|</span>
          <span><i class="ring" style="border-color:#ef4444"></i>班均薄弱</span>
          <span><i class="ring" style="border-color:#f59e0b"></i>巩固中</span>
          <span><i class="ring" style="border-color:#10b981"></i>已掌握</span>
          <span><i class="ring" style="border-color:#e2e8f0"></i>未测评</span>
          <template v-if="colorMode === 'difficulty'">
            <span v-for="t in DIFF_TIERS" :key="t.label">
              <i class="dot" :style="{ background: t.color }"></i>{{ t.label }}
            </span>
          </template>
          <template v-else>
            <span><i class="dot" style="background:#a5b4fc"></i>识记</span>
            <span><i class="dot" style="background:#6366f1"></i>理解</span>
            <span><i class="dot" style="background:#4338ca"></i>应用</span>
            <span><i class="dot" style="background:#1e1b4b"></i>分析</span>
          </template>
        </template>
        <template v-else>
          <template v-if="colorMode === 'mastery'">
            <span><i class="dot" style="background:#ef4444"></i>薄弱 &lt;0.5</span>
            <span><i class="dot" style="background:#f59e0b"></i>巩固中 0.5~0.75</span>
            <span><i class="dot" style="background:#10b981"></i>已掌握 ≥0.75</span>
            <span><i class="dot" style="background:#cbd5e1"></i>未测评</span>
          </template>
          <template v-else>
            <span v-for="t in DIFF_TIERS" :key="t.label">
              <i class="dot" :style="{ background: t.color }"></i>{{ t.label }}
            </span>
          </template>
          <span class="sep">|</span>
          <span><i class="lg" style="border-color:#6366f1"></i>先修</span>
          <span><i class="lg" style="border-color:#94a3b8"></i>关联</span>
        </template>
      </div>
    </div>

    <!-- 学生端：推荐学习路径 -->
    <div v-if="!isT && recommendedPath.length" class="reco-bar">
      <span class="reco-title">推荐学习路径</span>
      <div class="reco-list">
        <el-tag
          v-for="(p, i) in recommendedPath"
          :key="p.tag_id"
          :type="i === 0 ? 'danger' : 'info'"
          :effect="i === 0 ? 'dark' : 'plain'"
          class="reco-tag"
          @click="pick(p.tag_id)"
        >
          {{ i + 1 }}. {{ p.name }}（θ={{ p.theta }}）
        </el-tag>
      </div>
    </div>

    <div class="zg-card graph-card">
      <el-empty
        v-if="emptyMsg"
        :description="emptyMsg"
        :image-size="90"
      />
      <div v-else ref="chartEl" class="chart-box" v-loading="!stats.nodes && busy"></div>
    </div>

    <!-- 节点详情抽屉 -->
    <el-drawer v-model="drawer" :title="detail.name || '知识点详情'" size="440px">
      <template v-if="detail.id">
        <template v-if="isT">
          <div class="dt-row"><span>认知层级</span>
            <el-select v-model="editNode.cognitive_level" size="small" style="width:130px">
              <el-option label="识记" value="remember" />
              <el-option label="理解" value="understand" />
              <el-option label="应用" value="apply" />
              <el-option label="分析" value="analyze" />
            </el-select>
          </div>
          <div class="dt-row"><span>难度</span>
            <el-slider v-model="editNode.difficulty" :min="0" :max="1" :step="0.05"
                       :format-tooltip="v => Math.round(v * 100) + '%'" style="width:200px" />
          </div>
          <div class="dt-row"><span>课标条目</span>
            <el-input v-model="editNode.curriculum_code" size="small" style="width:200px" />
          </div>
          <div class="desc-edit">
            <div class="lbl">一句话学科定义</div>
            <el-input v-model="editNode.desc" type="textarea" :rows="3" maxlength="200" show-word-limit />
          </div>
          <el-button type="primary" size="small" style="margin: 8px 0 12px" @click="saveNode">
            保存节点属性（AI 重建不覆盖）
          </el-button>
          <el-alert v-if="!detail.pages?.length" type="warning" :closable="false" show-icon
                    title="该知识点暂无 PPT，可直接生成一份课件" style="margin:8px 0 4px" />
          <el-button type="success" size="small" style="margin: 8px 0 12px 8px"
                     :loading="pptBusy" @click="genNodePpt">
            {{ detail.pages?.length ? '重新生成知识点PPT' : '生成知识点PPT' }}
          </el-button>
        </template>
        <template v-else>
          <div class="dt-row"><span>我的掌握度</span>
            <b :style="{ color: masteryColor(detail.id) }">
              {{ thetaText(detail.id) }}
            </b>
          </div>
          <div class="dt-row"><span>认知层级</span><el-tag size="small">{{ lvName(detail.cognitive_level) }}</el-tag></div>
          <div class="dt-row"><span>难度</span><b>{{ Math.round((detail.difficulty || 0) * 100) }}%</b></div>
          <p class="desc">{{ detail.desc }}</p>
        </template>

        <h4>先修知识点（学它之前必须先会）</h4>
        <el-empty v-if="!detail.prereq?.length" description="暂无先修依赖" :image-size="50" />
        <el-tag v-for="p in detail.prereq" :key="p.id" class="pq" @click="pick(p.id)" style="cursor:pointer">
          {{ p.name }}（{{ Math.round(p.confidence * 100) }}%）
        </el-tag>

        <h4>关联课件页（{{ detail.pages?.length || 0 }}）</h4>
        <div v-for="pg in detail.pages" :key="pg.ppt_id + '-' + pg.page_no" class="pgrow"
             @click="isT ? $router.push(`/teacher/ppt/${pg.ppt_id}`) : null">
          <ZgIcon name="page" /> 课件{{ pg.ppt_id }} 第{{ pg.page_no }}页 · {{ pg.title }}
        </div>

        <h4>学习热度</h4>
        <div class="dt-row"><span>相关题目</span><b>{{ detail.quiz_count }}</b></div>

        <template v-if="isT">
          <h4>班级学情（图谱热力环）</h4>
          <div class="dt-row">
            <span>班级平均掌握度</span>
            <b v-if="detail.class_avg_theta != null"
               :style="{ color: heatColor(detail.class_avg_theta) }">
              θ={{ detail.class_avg_theta }} · {{ stateName(stateOf(detail.class_avg_theta)) }}
            </b>
            <b v-else style="color:#94a3b8">暂无测评数据</b>
          </div>
          <div class="dt-row"><span>已测评 / 薄弱人数</span>
            <b>{{ detail.class_tested || 0 }} 人 / {{ detail.weak_students || 0 }} 人</b>
          </div>
          <div v-if="detail.weak_student_list?.length" class="weak-list">
            <div class="weak-title">薄弱学生（点击查看个人看板）</div>
            <div v-for="s in detail.weak_student_list" :key="s.user_id" class="weak-row"
                 @click="goStudent(s.user_id)">
              <span class="wname">{{ s.name }}</span>
              <el-tag size="small" :type="s.theta < 0.5 ? 'danger' : 'warning'">
                θ={{ s.theta }}
              </el-tag>
              <span class="wclass">{{ s.class_name || '未分班' }}</span>
              <span class="wgo">查看 →</span>
            </div>
          </div>
          <el-empty v-else description="该知识点暂无学生薄弱记录" :image-size="46" />
        </template>

        <template v-else>
          <el-alert v-if="weakChain.has(detail.id)" type="warning" :closable="false" show-icon
                    style="margin:8px 0"
                    title="该节点处于你的前置未掌握链上：右侧红圈节点是更应先补的基础。" />
          <div class="stu-acts">
            <el-button type="danger" plain size="small" @click="startMicro">
              Juno 定向微课
            </el-button>
            <el-button type="warning" plain size="small" :loading="variantBusy" @click="genVariants">
              Sage 靶向变式题
            </el-button>
            <el-button size="small" @click="askQuestion">发起提问</el-button>
            <el-button size="small" @click="$router.push('/student/weakness')">去薄弱清单</el-button>
          </div>
        </template>
      </template>
    </el-drawer>

    <!-- 连线修改浮窗 -->
    <el-dialog v-model="edgeDrawer" title="修改知识关系" width="420px">
      <div class="edge-line">
        <span class="nd">{{ nodeName(edgeForm.source) }}</span>
        <el-icon><Right /></el-icon>
        <span class="nd">{{ nodeName(edgeForm.target) }}</span>
      </div>
      <el-radio-group v-model="edgeForm.type" size="small" style="margin:12px 0">
        <el-radio-button value="prerequisite">先修</el-radio-button>
        <el-radio-button value="related">关联</el-radio-button>
        <el-radio-button value="extends">延伸</el-radio-button>
      </el-radio-group>
      <div class="dt-row"><span>置信度</span>
        <el-slider v-model="edgeForm.confidence" :min="0.1" :max="1" :step="0.05"
                   :format-tooltip="v => Math.round(v * 100) + '%'" style="width:200px" />
      </div>
      <p v-if="edgeForm.reason" class="desc">判定理由：{{ edgeForm.reason }}</p>
      <template #footer>
        <el-button size="small" type="danger" plain @click="deleteEdge">删除连线</el-button>
        <el-button size="small" @click="reverseEdge">反转方向</el-button>
        <el-button size="small" type="primary" @click="saveEdge">保存修改</el-button>
      </template>
    </el-dialog>

    <!-- 教师修订工作台 -->
    <el-drawer v-model="reviewDrawer" title="修改工作台 · 只需审阅可疑边" size="760px">
      <el-alert
        type="info"
        :closable="false"
        title="AI 已完成全连通建图。列表已按「低置信度 / 算法自动补全边」优先排序，你只需处理可疑连线；改类型、反转方向、删除即可，AI 重建不会覆盖你的修订，也不会复活你删除的边。"
      />
      <div class="rev-toolbar">
        <el-input v-model="revFilter" size="small" placeholder="筛选节点名称..." clearable style="width: 180px" />
        <span class="rev-count">可疑边 {{ suspiciousCount }} / 全部 {{ edges.length }}</span>
        <el-button size="small" type="danger" plain :disabled="!selectedEdges.length" @click="batchDeleteEdges">
          批量删除 ({{ selectedEdges.length }})
        </el-button>
        <el-button size="small" type="success" plain :disabled="!selectedEdges.length" @click="batchConfirmEdges">
          批量确认无误
        </el-button>
      </div>
      <el-table
        :data="reviewEdges"
        size="small"
        max-height="420"
        @selection-change="val => selectedEdges = val"
      >
        <el-table-column type="selection" width="42" />
        <el-table-column label="源节点（先修）" min-width="120">
          <template #default="{ row }">{{ nodeName(row.source) }}</template>
        </el-table-column>
        <el-table-column label="关系类型" width="112">
          <template #default="{ row }">
            <el-select v-model="row.type" size="small" @change="val => updateEdgeType(row, val)">
              <el-option label="先修" value="prerequisite" />
              <el-option label="关联" value="related" />
              <el-option label="延伸" value="extends" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="目标节点（后置）" min-width="120">
          <template #default="{ row }">{{ nodeName(row.target) }}</template>
        </el-table-column>
        <el-table-column label="置信度" width="80" align="center">
          <template #default="{ row }">{{ Math.round(row.confidence * 100) }}%</template>
        </el-table-column>
        <el-table-column label="标记" width="120">
          <template #default="{ row }">
            <el-tag v-if="row.low_confidence" size="small" type="warning">低置信</el-tag>
            <el-tag v-if="row.is_auto_bridged" size="small" type="danger" style="margin-left:4px">算法补全</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdge(row)">修改</el-button>
            <el-button link type="danger" size="small" @click="deleteSingleEdge(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-collapse v-model="addCollapse" class="rev-add-collapse">
        <el-collapse-item title="补充遗漏边（兜底，仅 AI 确实漏掉时使用）" name="add">
          <div class="fixrow">
            <el-select v-model="addForm.from" size="small" placeholder="先修节点" filterable style="width:170px">
              <el-option v-for="n in nodes" :key="n.id" :label="n.name" :value="n.id" />
            </el-select>
            <span>→</span>
            <el-select v-model="addForm.to" size="small" placeholder="后置节点" filterable style="width:170px">
              <el-option v-for="n in nodes" :key="n.id" :label="n.name" :value="n.id" />
            </el-select>
            <el-button size="small" type="primary" @click="addEdge">添加先修边</el-button>
          </div>
        </el-collapse-item>
      </el-collapse>
    </el-drawer>

    <!-- 同步给学生 -->
    <el-dialog v-model="syncDialog" title="同步给学生" width="560px">
      <el-alert
        type="warning"
        :closable="false"
        title="同步会冻结当前工作区为新版本快照，学生端只会看到已同步的正式图谱。"
      />
      <div class="sync-form">
        <div class="dt-row"><span>同步范围</span>
          <el-radio-group v-model="syncForm.scope" size="small">
            <el-radio-button value="all">全部学生</el-radio-button>
            <el-radio-button value="class">指定班级</el-radio-button>
          </el-radio-group>
        </div>
        <div v-if="syncForm.scope === 'class'" class="dt-row"><span>班级名称</span>
          <el-select v-model="syncForm.class_name" size="small" style="width:200px"
                     placeholder="请选择班级" filterable>
            <el-option v-for="c in classOptions" :key="c" :label="c" :value="c" />
          </el-select>
        </div>
        <div class="dt-row"><span>更新说明</span>
          <el-input v-model="syncForm.sync_note" size="small" style="width:260px" placeholder="如：已修正第3章先修边" />
        </div>
      </div>
      <h4>历史同步版本</h4>
      <el-table :data="versions" size="small" max-height="200">
        <el-table-column prop="version" label="版本" width="70">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column prop="class_name" label="范围" width="110">
          <template #default="{ row }">{{ row.class_name || '全部学生' }}</template>
        </el-table-column>
        <el-table-column prop="sync_note" label="说明" min-width="140" show-overflow-tooltip />
        <el-table-column prop="published_at" label="时间" width="160" />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="row.is_active ? 'success' : 'info'">
              {{ row.is_active ? '生效中' : '历史' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button size="small" @click="syncDialog = false">取消</el-button>
        <el-button size="small" type="success" :loading="syncing" @click="confirmSync">
          确认同步
        </el-button>
      </template>
    </el-dialog>

    <!-- 生成知识点PPT -->
    <el-dialog v-model="pptDlg" :title="`生成知识点PPT · ${pptName}`" width="460px" :close-on-click-modal="false">
      <TaskProgress v-if="pptTask" :task-id="pptTask" @done="onPptDone" @failed="onPptFailed" />
      <p class="ppt-tip">AI 将基于该知识点的定义、认知层级与先修关系，生成约 8 页课件并自动打标入库。</p>
    </el-dialog>

    <!-- 学生：Sage 靶向变式题 -->
    <el-dialog v-model="variantDlg" :title="`靶向变式题 · ${detail.name || ''}`" width="640px">
      <el-empty v-if="!variants.length" description="暂未生成题目" :image-size="60" />
      <div v-for="(q, i) in variants" :key="i" class="vq">
        <div class="vq-stem">{{ i + 1 }}. {{ q.stem }}</div>
        <div v-if="q.options?.length" class="vq-opts">
          <div v-for="(o, j) in q.options" :key="j">{{ String.fromCharCode(65 + j) }}. {{ o }}</div>
        </div>
        <div class="vq-ans">答案：{{ q.answer || '略' }}</div>
        <div v-if="q.explanation" class="vq-exp">解析：{{ q.explanation }}</div>
      </div>
      <template #footer>
        <el-button size="small" @click="variantDlg = false">关闭</el-button>
        <el-button size="small" type="warning" @click="$router.push('/student/weakness')">
          去薄弱清单里练
        </el-button>
      </template>
    </el-dialog>

    <!-- 学生：Juno 定向微课 -->
    <el-dialog v-model="microDlg" :title="`Juno 定向微课 · ${detail.name || ''}`" width="480px">
      <p class="micro-tip">
        将基于该知识点已有课件页自动生成约 3 分钟微课（讲稿 → 配音 → 视频），完成后直接进入学习页。
      </p>
      <TaskProgress v-if="microTaskId" :task-id="microTaskId"
                    @done="onMicroDone" @failed="onMicroFailed" />
    </el-dialog>

    <TaskProgress v-if="taskId" :task-id="taskId" @done="onBuildDone" @failed="onBuildFailed" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Right } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import { lunaApi, askApi, assetApi, outlineApi, courseApi, statsApi, junoApi, sageApi } from '@/api'
import { useUserStore } from '@/stores/user'
import TaskProgress from '@/components/TaskProgress.vue'
import ZgIcon from '@/components/ZgIcon.vue'

const store = useUserStore()
const isT = store.role === 'teacher' || store.role === 'admin'
const subject = ref('计算机')
const courses = ref([])
const nodes = ref([]), edges = ref([]), stats = ref({})
const syncInfo = ref({}), emptyMsg = ref('')
const chartEl = ref(null)
const drawer = ref(false), detail = ref({})
const editNode = ref({ cognitive_level: 'understand', difficulty: 0.5, curriculum_code: '', desc: '' })
const busy = ref(false), taskId = ref(0)
const searchKw = ref('')
const reviewDrawer = ref(false), revFilter = ref(''), selectedEdges = ref([]), addCollapse = ref([])
const edgeDrawer = ref(false)
const edgeForm = ref({ source: 0, target: 0, type: 'related', confidence: 1, reason: '' })
const syncDialog = ref(false), syncing = ref(false)
const syncForm = ref({ scope: 'all', class_name: '', sync_note: '' })
const classOptions = ref([])
const versions = ref([])
const path = ref([])
const addForm = ref({ from: 0, to: 0 })
const pptDlg = ref(false), pptTask = ref(0), pptName = ref(''), pptBusy = ref(false)
// 教师端学情叠加（班级平均掌握度热力环）
const mastery = ref({ nodes: {}, students: 0, tested_students: 0 })
// 学生端：前置未掌握依赖链 + 一键微课/变式题
const variantDlg = ref(false), variants = ref([]), variantBusy = ref(false)
const microDlg = ref(false), microTaskId = ref(0)
let chart = null
const router = useRouter()
const route = useRoute()

const LV_COLOR = { remember: '#a5b4fc', understand: '#6366f1', apply: '#4338ca', analyze: '#1e1b4b' }
const MASTERY_COLOR = { weak: '#ef4444', improving: '#f59e0b', mastered: '#10b981', untested: '#cbd5e1' }
// 难度分级配色：绿(基础) → 蓝(中等) → 橙(较难) → 红(高难)
const DIFF_TIERS = [
  { max: 0.35, color: '#22c55e', label: '基础 <35%' },
  { max: 0.55, color: '#3b82f6', label: '中等 35~55%' },
  { max: 0.75, color: '#f59e0b', label: '较难 55~75%' },
  { max: 1.01, color: '#ef4444', label: '高难 ≥75%' }
]
// 教师默认难度分级；学生固定按掌握度着色（不提供切换下拉框）
const colorMode = ref(isT ? 'difficulty' : 'mastery')
const colorOptions = computed(() => isT
  ? [{ label: '难度分级', value: 'difficulty' }, { label: '认知层级', value: 'level' }]
  : [{ label: '掌握度', value: 'mastery' }, { label: '难度分级', value: 'difficulty' }])
const TYPE_STYLE = {
  prerequisite: { color: '#6366f1', width: 2.2, curveness: 0.12 },
  related: { color: '#7b8ba3', width: 1.4, type: 'dashed', curveness: 0.2 },
  extends: { color: '#f59e0b', width: 1.4, type: 'dotted', curveness: 0.25 }
}

onMounted(async () => {
  if (isT) {
    try { courses.value = await courseApi.list() } catch { courses.value = [] }
    if (route.query.subject) subject.value = String(route.query.subject)
    else if (courses.value.length && !courses.value.some(c => c.name === subject.value))
      subject.value = courses.value[0].name
  } else if (route.query.subject) {
    subject.value = String(route.query.subject)   // 学生端课程由入口带入，不请求教师课程接口
  }
  await load()
  window.addEventListener('resize', () => chart?.resize())
})
function onSubject() {
  detail.value = {}
  path.value = []
  load()
}
if (route.query.node) queueMicrotask(() => pick(+route.query.node))

const nodeMap = computed(() => {
  const m = {}
  for (const n of nodes.value) m[String(n.id)] = n
  return m
})
const nodeName = id => nodeMap.value[String(id)]?.name || `#${id}`
const suspiciousCount = computed(() =>
  edges.value.filter(e => e.low_confidence || e.is_auto_bridged).length)
const connectivity = computed(() => {
  const total = stats.value.nodes || 0
  if (!total) return 100
  return Math.round((1 - (stats.value.isolated || 0) / total) * 100)
})
const reviewEdges = computed(() => {
  const kw = revFilter.value.trim().toLowerCase()
  const list = edges.value.filter(e =>
    !kw || nodeName(e.source).toLowerCase().includes(kw) ||
    nodeName(e.target).toLowerCase().includes(kw))
  return [...list].sort((a, b) =>
    (b.low_confidence - a.low_confidence) ||
    (b.is_auto_bridged - a.is_auto_bridged) ||
    (a.confidence - b.confidence))
})
const recommendedPath = computed(() =>
  path.value.filter(p => p.need_review || p.mastery_state === 'untested').slice(0, 6))

function stateOf(th) {
  if (th == null) return 'untested'
  return th < 0.5 ? 'weak' : th < 0.75 ? 'improving' : 'mastered'
}
function stateName(s) {
  return ({ weak: '薄弱', improving: '巩固中', mastered: '已掌握', untested: '未测评' }[s] || s)
}
function heatColor(th) {
  return MASTERY_COLOR[stateOf(th)] || MASTERY_COLOR.untested
}
const masteryOf = id => (mastery.value.nodes || {})[String(id)] || null

/* 学生端：沿先修边反向追溯「前置未掌握链」——先补红圈节点再学当前节点 */
const weakChain = computed(() => {
  const set = new Set()
  if (isT) return set
  const reverse = {}
  for (const e of edges.value) {
    if (e.type !== 'prerequisite') continue
    ;(reverse[e.target] = reverse[e.target] || []).push(e.source)
  }
  const byId = nodeMap.value
  const stack = Object.values(byId)
    .filter(n => n.mastery_state === 'weak' || n.mastery_state === 'improving')
    .map(n => n.id)
  const seen = new Set(stack.map(String))
  while (stack.length) {
    const id = stack.pop()
    for (const pre of (reverse[id] || [])) {
      if (seen.has(String(pre))) continue
      const p = byId[String(pre)]
      if (!p) continue
      const th = p.mastery_theta
      if (th == null || th < 0.75) {
        seen.add(String(pre))
        set.add(pre)
        stack.push(pre)
      }
    }
  }
  return set
})

function goStudent(uid) {
  if (!uid) return
  drawer.value = false
  router.push(`/teacher/board/student/${uid}`)
}

const lvName = l => ({ remember: '识记', understand: '理解', apply: '应用', analyze: '分析' }[l] || l)
function masteryColor(id) {
  const n = nodeMap.value[String(id)]
  return MASTERY_COLOR[n?.mastery_state] || MASTERY_COLOR.untested
}
function thetaText(id) {
  const n = nodeMap.value[String(id)]
  if (!n || n.mastery_theta === null || n.mastery_theta === undefined) return '未测评'
  return `${n.mastery_theta} · ${({ weak: '薄弱', improving: '巩固中', mastered: '已掌握' }[n.mastery_state] || '')}`
}

async function load() {
  const d = await lunaApi.graph(subject.value, isT ? 'draft' : 'published')
  if (d.empty) {
    emptyMsg.value = d.message || '暂无已同步的知识图谱'
    nodes.value = []; edges.value = []; stats.value = {}; syncInfo.value = {}
    path.value = []
  } else {
    emptyMsg.value = ''
    nodes.value = d.nodes || []
    edges.value = d.edges || []
    stats.value = d.stats || {}
    syncInfo.value = d.sync_status || d.sync || {}
    if (!isT) {
      try { path.value = await lunaApi.path(subject.value) } catch { path.value = [] }
    }
  }
  if (isT) {
    try { mastery.value = await lunaApi.mastery(subject.value) }
    catch { mastery.value = { nodes: {}, students: 0, tested_students: 0 } }
  } else {
    mastery.value = { nodes: {}, students: 0, tested_students: 0 }
  }
  await nextTick()
  render()
}

function render() {
  if (!chartEl.value || emptyMsg.value || !nodes.value.length) {
    chart?.dispose()
    chart = null
    return
  }
  chart?.dispose()
  chart = echarts.init(chartEl.value)
  const kw = searchKw.value.trim().toLowerCase()

  chart.setOption({
    tooltip: {
      backgroundColor: 'rgba(15, 23, 42, 0.92)',
      borderWidth: 0,
      textStyle: { color: '#f8fafc', fontSize: 13 },
      formatter: p => {
        if (p.dataType === 'node') {
          if (!isT) {
            const chain = weakChain.value.has(Number(p.data.id))
              ? '<br/><span style="color:#fca5a5">前置未掌握：建议先补红圈节点</span>' : ''
            return `<b>${p.data.name}</b><br/>掌握度 ${p.data.thetaText}<br/>难度 ${Math.round((p.data.diff || 0) * 100)}%${chain}`
          }
          const m = p.data.avgTheta
          const heat = m == null ? '<br/><span style="color:#94a3b8">班级暂无测评</span>'
            : `<br/>班均掌握度 θ=${m}（薄弱 ${p.data.weakCount || 0} 人 / 已测 ${p.data.tested || 0} 人）`
          return `<b>${p.data.name}</b><br/>${lvName(p.data.lv)} · 难度 ${Math.round((p.data.diff || 0) * 100)}%<br/>课件 ${p.data.pages} 页 · 题 ${p.data.questions}${heat}`
        }
        const e = p.data
        return `${nodeName(e.source)} → ${nodeName(e.target)}<br/>` +
          `${({ prerequisite: '先修', related: '关联', extends: '延伸' }[e.type] || e.type)} · 置信度 ${Math.round((e.confidence || 0) * 100)}%` +
          (e.reason ? `<br/>理由：${e.reason}` : '') +
          (e.is_auto_bridged ? '<br/>（算法连通性补全）' : '')
      }
    },
    series: [{
      type: 'graph',
      layout: 'force',
      roam: true,
      draggable: true,
      circular: { rotateLabel: true },
      // 默认力导向：初始环形、节点可自由拖拽，整体呈大致圆形
      force: {
        initLayout: 'circular',
        repulsion: Math.min(1800, 500 + nodes.value.length * 16),
        edgeLength: [90, 190],
        gravity: 0.06,
        friction: 0.2
      },
      labelLayout: { hideOverlap: true },
      emphasis: { focus: 'adjacency', lineStyle: { width: 3.5 } },
      label: {
        show: true,
        position: 'bottom',
        fontSize: 12,
        fontWeight: 600,
        color: '#1e293b',
        backgroundColor: 'rgba(255,255,255,0.85)',
        borderRadius: 4,
        padding: [2, 5]
      },
      edgeSymbol: ['none', 'arrow'],
      edgeSymbolSize: 8,
      data: nodes.value.map(n => {
        const hit = kw && n.name.toLowerCase().includes(kw)
        const isReco = !isT && n.recommended
        const m = isT ? masteryOf(n.id) : null
        const chain = !isT && weakChain.value.has(n.id)
        // 教师端：内圈=难度/层级色，外环=班级平均掌握度热力色
        const ringColor = isT
          ? (m && m.avg_theta != null ? heatColor(m.avg_theta) : '#e2e8f0')
          : (chain ? '#ef4444' : isReco ? '#ef4444' : '#fff')
        return {
          id: String(n.id),
          _id: n.id,
          name: n.name,
          symbolSize: (hit || isReco || chain) ? (n.symbolSize || 28) * 1.25 : (n.symbolSize || 28),
          lv: n.level,
          diff: n.difficulty,
          pages: n.pages,
          questions: n.questions,
          thetaText: thetaText(n.id),
          avgTheta: m && m.avg_theta != null ? m.avg_theta : null,
          weakCount: m ? m.weak_count : 0,
          tested: m ? m.tested : 0,
          itemStyle: {
            color: hit ? '#f59e0b' : nodeFill(n),
            borderColor: ringColor,
            borderType: chain ? 'dashed' : 'solid',
            borderWidth: isT ? (m && m.avg_theta != null ? 5 : 2)
              : (chain ? 3 : isReco ? 3 : 2),
            shadowBlur: hit || isReco || (isT && m) ? 18 : 10,
            shadowColor: chain ? 'rgba(239,68,68,0.45)'
              : (isT && m) ? 'rgba(16,185,129,0.18)' : 'rgba(79,70,229,0.22)'
          }
        }
      }),
      links: edges.value.map(e => {
        const st = TYPE_STYLE[e.type] || TYPE_STYLE.related
        const low = e.low_confidence
        const bridge = e.is_auto_bridged && !low
        return {
          source: String(e.source),
          target: String(e.target),
          type: e.type,
          confidence: e.confidence,
          reason: e.reason,
          is_auto_bridged: e.is_auto_bridged,
          lineStyle: {
            ...st,
            color: low ? '#f59e0b' : bridge ? '#0ea5e9' : st.color,
            type: low ? 'dashed' : st.type,
            width: low ? 2.4 : bridge ? 1.8 : st.width,
            opacity: e.type === 'prerequisite' ? 0.9 : 0.72
          }
        }
      })
    }]
  })

  chart.on('click', p => {
    if (p.dataType === 'node') pick(+p.data.id)
    else if (p.dataType === 'edge' && isT) openEdge(p.data)
  })
}

function difficultyColor(d) {
  const v = Number(d ?? 0.5)
  return (DIFF_TIERS.find(t => v < t.max) || DIFF_TIERS[DIFF_TIERS.length - 1]).color
}

function nodeFill(n) {
  if (colorMode.value === 'mastery') return MASTERY_COLOR[n.mastery_state] || MASTERY_COLOR.untested
  if (colorMode.value === 'difficulty') return difficultyColor(n.difficulty)
  return LV_COLOR[n.level] || '#6366f1'
}

async function pick(id) {
  detail.value = await lunaApi.node(id)
  if (isT) {
    editNode.value = {
      cognitive_level: detail.value.cognitive_level || 'understand',
      difficulty: detail.value.difficulty ?? 0.5,
      curriculum_code: detail.value.curriculum_code || '',
      desc: detail.value.desc || ''
    }
  }
  drawer.value = true
}

async function saveNode() {
  await lunaApi.updateNode(detail.value.id, editNode.value)
  ElMessage.success('节点属性已保存（AI 重建不会覆盖教师微调）')
  drawer.value = false
  await load()
}

// 从图谱节点直接生成该知识点的讲解 PPT（复用备课链路：文本素材 → AI大纲/PPT）
async function genNodePpt() {
  if (!detail.value?.id) return
  pptBusy.value = true
  try {
    const desc = editNode.value.desc || detail.value.desc || ''
    const level = editNode.value.cognitive_level || detail.value.cognitive_level
    const diff = editNode.value.difficulty ?? detail.value.difficulty ?? 0.5
    const content = [
      `知识点：${detail.value.name}`,
      desc,
      detail.value.curriculum_code ? `课标条目：${detail.value.curriculum_code}` : '',
      `认知层级：${lvName(level)}；难度：${Math.round(diff * 100)}%`,
      detail.value.prereq?.length
        ? `先修知识点：${detail.value.prereq.map(p => p.name).join('、')}`
        : ''
    ].filter(Boolean).join('\n')
    const asset = await assetApi.addText({
      title: `知识点PPT：${detail.value.name}`, content
    })
    const r = await outlineApi.genPptFromAsset(asset.asset_id, { page_hint: 8, tag_id: detail.value.id })
    pptName.value = detail.value.name
    pptTask.value = r.task_id
    pptDlg.value = true
  } catch { /* 接口错误由拦截器提示 */ } finally {
    pptBusy.value = false
  }
}

function onPptDone(result) {
  pptTask.value = 0
  pptDlg.value = false
  if (result?.ppt_id) {
    ElMessage.success('知识点PPT已生成，正在打开课件')
    router.push(`/teacher/ppt/${result.ppt_id}`)
  } else {
    ElMessage.success('知识点PPT已生成，可在 PPT 生成中心查看')
  }
}

function onPptFailed(msg) {
  pptTask.value = 0
  ElMessage.error('知识点PPT生成失败：' + (msg || '未知错误'))
}

async function build() {
  busy.value = true
  try {
    const d = await lunaApi.build(subject.value)
    taskId.value = d.task_id
  } finally {
    busy.value = false
  }
}

async function onBuildDone(result) {
  await load()
  const c = result || {}
  ElMessage.success(
    `AI 构图完成：连通分量 ${c.components ?? '—'}，孤立节点 ${c.isolated ?? 0}，` +
    `破环 ${c.removed_cycles ?? 0}，约简 ${c.reduced ?? 0}，缝合 ${c.auto_bridged ?? 0}`)
  if (suspiciousCount.value) reviewDrawer.value = true
  taskId.value = 0
}

function onBuildFailed(msg) {
  ElMessage.error('AI 构图失败：' + (msg || '未知错误'))
  taskId.value = 0
}

function openEdge(e) {
  edgeForm.value = {
    source: +e.source,
    target: +e.target,
    type: e.type,
    confidence: e.confidence ?? 1,
    reason: e.reason || ''
  }
  edgeDrawer.value = true
}

async function saveEdge() {
  try {
    await lunaApi.reviseEdge({
      from_id: edgeForm.value.source,
      to_id: edgeForm.value.target,
      relation_type: edgeForm.value.type,
      confidence: edgeForm.value.confidence
    })
    ElMessage.success('关系已更新（教师修订已锁定）')
    edgeDrawer.value = false
    await load()
  } catch { /* 环路由拦截器提示 */ }
}

async function reverseEdge() {
  try {
    await lunaApi.reviseEdge({
      from_id: edgeForm.value.source,
      to_id: edgeForm.value.target,
      relation_type: edgeForm.value.type,
      confidence: edgeForm.value.confidence,
      reverse: true
    })
    ElMessage.success('已反转连线方向')
    edgeDrawer.value = false
    await load()
  } catch { /* 环路由拦截器提示 */ }
}

async function deleteEdge() {
  await lunaApi.reviseEdge({
    from_id: edgeForm.value.source,
    to_id: edgeForm.value.target,
    delete: true
  })
  ElMessage.success('已删除（AI 重建不会复活该边）')
  edgeDrawer.value = false
  await load()
}

async function updateEdgeType(row, relationType) {
  try {
    await lunaApi.reviseEdge({
      from_id: +row.source,
      to_id: +row.target,
      relation_type: relationType,
      confidence: row.confidence
    })
    ElMessage.success('关系类型已更新')
    await load()
  } catch {
    await load()
  }
}

async function deleteSingleEdge(row) {
  await lunaApi.reviseEdge({ from_id: +row.source, to_id: +row.target, delete: true })
  ElMessage.success('已删除该关系边')
  await load()
}

async function batchDeleteEdges() {
  for (const row of selectedEdges.value) {
    await lunaApi.reviseEdge({ from_id: +row.source, to_id: +row.target, delete: true })
  }
  ElMessage.success(`已批量删除 ${selectedEdges.value.length} 条关系边`)
  selectedEdges.value = []
  await load()
}

async function batchConfirmEdges() {
  const rows = [...selectedEdges.value]
  for (const row of rows) {
    await lunaApi.reviseEdge({
      from_id: +row.source,
      to_id: +row.target,
      relation_type: row.type,
      confidence: 1
    })
  }
  ElMessage.success(`已确认 ${rows.length} 条关系边无误`)
  selectedEdges.value = []
  await load()
}

async function addEdge() {
  const { from, to } = addForm.value
  if (!from || !to || from === to) return ElMessage.warning('请选择两个不同节点')
  try {
    await lunaApi.reviseEdge({ from_id: from, to_id: to, relation_type: 'prerequisite' })
    ElMessage.success('先修边已保存')
    addForm.value = { from: 0, to: 0 }
    await load()
  } catch { /* 环路由拦截器提示 */ }
}

async function openSync() {
  syncForm.value = { scope: 'all', class_name: '', sync_note: '' }
  versions.value = await lunaApi.versions(subject.value)
  try {
    const d = await statsApi.classBoard()
    classOptions.value = (d.classes || []).filter(c => c && c !== '未分班')
  } catch { classOptions.value = [] }
  syncDialog.value = true
}

async function confirmSync() {
  if (syncForm.value.scope === 'class' && !syncForm.value.class_name)
    return ElMessage.warning('请选择要同步的班级')
  syncing.value = true
  try {
    const d = await lunaApi.syncGraph({
      subject: subject.value,
      class_name: syncForm.value.scope === 'class' ? syncForm.value.class_name : '',
      sync_note: syncForm.value.sync_note
    })
    ElMessage.success(`已同步给学生：v${d.version}（${d.class_name || '全部学生'}）`)
    syncDialog.value = false
    await load()
  } catch { /* 拓扑环等错误由拦截器提示 */ } finally {
    syncing.value = false
  }
}

async function startMicro() {
  if (!detail.value?.id) return
  microDlg.value = true
  microTaskId.value = 0
  try {
    const d = await junoApi.microOne(detail.value.id)
    microTaskId.value = d.task_id
  } catch { microDlg.value = false }
}

function onMicroDone(r) {
  microTaskId.value = 0
  const lid = r?.lecture_id
  if (lid) {
    microDlg.value = false
    ElMessage.success('微课已生成，正在进入学习页')
    router.push(`/student/learn/${lid}`)
  } else {
    ElMessage.warning('微课已生成，但未返回视频记录，请到任务中心查看')
  }
}

function onMicroFailed(msg) {
  microTaskId.value = 0
  ElMessage.error('微课生成失败：' + (msg || '未知错误'))
}

async function genVariants() {
  if (!detail.value?.id) return
  variantBusy.value = true
  try {
    const r = await sageApi.variants({ tag_id: detail.value.id, count: 3 })
    variants.value = r.questions || []
    variantDlg.value = true
    if (!variants.value.length) ElMessage.info('AI 暂未返回变式题，可稍后重试')
  } catch { /* 拦截器已提示 */ } finally { variantBusy.value = false }
}

async function askQuestion() {
  try {
    const { value } = await ElMessageBox.prompt(
      `请描述你在「${detail.value.name}」上的疑问`, '发起提问',
      { confirmButtonText: '发送给教师', cancelButtonText: '取消' })
    if (!value || !value.trim()) return
    await askApi.create({ question: value.trim(), source: 'manual' })
    ElMessage.success('已提交给教师，答疑后会通知你')
  } catch { /* 取消 */ }
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; gap: 12px; flex-wrap: wrap; }
.actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.subj-label { font-size: 13px; color: #64748b; padding: 0 4px; }
.btn-count {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border-radius: 999px;
  background: #ef4444;
  color: #fff;
  font-size: 12px;
  line-height: 17px;
  vertical-align: 1px;
}
.statline { display: flex; justify-content: space-between; gap: 16px; font-size: 13px; color: #64748b; margin-bottom: 12px; flex-wrap: wrap; align-items: center; }
.stat-chips { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.chip { background: #fff; border: 1px solid var(--zg-border); padding: 4px 12px; border-radius: 999px; font-size: 13px; }
.chip b { color: var(--zg-primary); margin-left: 3px; }
.chip-warn { background: #fef3c7; border-color: #fde68a; color: #b45309; font-weight: 600; }
.chip-ok { background: #ecfdf5; border-color: #a7f3d0; color: #047857; font-weight: 600; }
.legend { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.sep { color: #cbd5e1; }
.reco-bar { display: flex; align-items: center; gap: 12px; background: #fff; border: 1px solid var(--zg-border); border-radius: 12px; padding: 10px 14px; margin-bottom: 12px; flex-wrap: wrap; }
.reco-title { font-weight: 700; color: #b45309; font-size: 13px; flex-shrink: 0; }
.reco-list { display: flex; gap: 8px; flex-wrap: wrap; }
.reco-tag { cursor: pointer; }
.graph-card { display: flex; padding: 8px; background: radial-gradient(circle at 50% 50%, #ffffff 0%, #f8fafc 100%); }
.chart-box { width: 100%; height: calc(100vh - 300px); min-height: 560px; }
.rev-toolbar { display: flex; align-items: center; gap: 10px; margin: 12px 0; flex-wrap: wrap; }
.rev-count { font-size: 13px; color: #64748b; }
.rev-add-collapse { margin-top: 16px; }
.edge-line { display: flex; align-items: center; gap: 10px; font-weight: 700; color: #1e293b; }
.edge-line .nd { background: #eef2ff; padding: 4px 10px; border-radius: 8px; }
.lg { border: 2px solid; width: 20px; display: inline-block; margin: 0 3px; vertical-align: middle; border-radius: 2px; height: 0; }
.dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; margin: 0 3px 0 8px; }
.dt-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 8px 0; border-bottom: 1px dashed var(--zg-border); font-size: 14px; color: #475569; }
.dt-row > span { flex-shrink: 0; }
.dt-row > b { min-width: 0; overflow-wrap: anywhere; text-align: right; }
.desc { font-size: 14px; color: #33415c; margin: 10px 0; overflow-wrap: anywhere; line-height: 1.6; }
.desc-edit { margin-top: 10px; }
.desc-edit .lbl { font-size: 13px; color: #64748b; margin-bottom: 6px; }
.sync-form { margin: 14px 0; }
h4 { margin: 16px 0 8px; font-size: 14.5px; color: var(--zg-primary); }
.pq { margin: 0 6px 6px 0; max-width: 100%; }
.pgrow { font-size: 13.5px; color: #475569; padding: 8px 12px; border-radius: 8px; background: #f5f8ff; margin-bottom: 6px; cursor: pointer; overflow-wrap: anywhere; }
.pgrow:hover { background: var(--zg-primary-soft); }
.fixrow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.ppt-tip { font-size: 13px; color: #64748b; margin-top: 8px; line-height: 1.6; }
.chip-heat { background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; font-weight: 600; }
.ring { width: 16px; height: 16px; border: 4px solid; border-radius: 50%; display: inline-block; margin: 0 4px; vertical-align: middle; }
.weak-list { margin-top: 10px; }
.weak-title { font-size: 13px; color: #64748b; margin-bottom: 6px; }
.weak-row { display: flex; align-items: center; gap: 8px; padding: 7px 8px; border-radius: 8px; cursor: pointer; }
.weak-row:hover { background: #f1f5f9; }
.weak-row .wname { font-weight: 600; color: #334155; }
.weak-row .wclass { font-size: 12px; color: #94a3b8; }
.weak-row .wgo { margin-left: auto; font-size: 12px; color: var(--zg-primary); }
.stu-acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.vq { padding: 10px 0; border-bottom: 1px dashed var(--zg-border); }
.vq-stem { font-weight: 600; color: #1e293b; margin-bottom: 4px; }
.vq-opts { color: #475569; font-size: 14px; line-height: 1.8; padding-left: 12px; }
.vq-ans { color: #059669; font-size: 14px; margin-top: 4px; }
.vq-exp { color: #64748b; font-size: 13.5px; margin-top: 4px; }
.micro-tip { font-size: 13.5px; color: #64748b; line-height: 1.7; margin-bottom: 10px; }

@media (max-width: 768px) {
  .head { flex-direction: column; align-items: stretch; }
  .actions { width: 100%; }
  .actions :deep(.el-input) { width: 100% !important; }
  .subj-label { padding: 0; }
}
</style>
