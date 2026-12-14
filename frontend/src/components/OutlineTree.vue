<template>
  <!-- 知识导图组件：ECharts思维导图（框架+详细知识点） + el-tree拖拽编辑双视图（模块2） -->
  <div>
    <el-radio-group v-model="view" size="small" style="margin-bottom:10px">
      <el-radio-button value="chart"><ZgIcon name="mind" /> 知识导图</el-radio-button>
      <el-radio-button value="edit"><ZgIcon name="edit" /> 拖拽编辑</el-radio-button>
    </el-radio-group>

    <!-- 视图1：ECharts 知识导图（节点=框架知识点，点开看详细内容） -->
    <div v-show="view === 'chart'">
      <div ref="chartEl" style="height:460px"></div>
      <div class="hint-bar">滚轮缩放 · 拖拽平移 · <b>点击节点</b>查看该知识点的详细内容
        <el-tag v-if="filling" size="small" type="warning" style="margin-left:8px">DeepSeek 正在填充知识点内容…</el-tag>
      </div>
      <el-dialog v-model="nodeDlg" :title="curNode.title || '知识点'" width="640px">
        <div class="nd-head">
          <el-tag size="small" :color="typeColor(curNode.node_type)" effect="dark" style="border:none;color:#fff">
            {{ typeName(curNode.node_type) }}</el-tag>
          <el-tag v-for="t in curNode.tags || (curNode.tag ? [curNode.tag] : [])" :key="t" size="small" effect="plain">{{ t }}</el-tag>
          <el-tag v-if="curNode.time_start" size="small" type="info">原视频 {{ Math.round(curNode.time_start) }}s</el-tag>
        </div>
        <div v-if="curNode.hints?.length" class="nd-hints">要点关键词：
          <el-tag v-for="h in curNode.hints" :key="h" size="small" type="success" effect="plain" style="margin:2px">{{ h }}</el-tag>
        </div>
        <div class="nd-content" v-if="curNode.content">{{ curNode.content }}</div>
        <el-empty v-else :image-size="48" description="内容填充中（框架已就绪，稍后刷新可见）" />
        <template #footer>
          <el-button v-if="curNode.time_start" @click="$emit('seek-video', curNode)">回看原视频片段</el-button>
          <el-button type="primary" @click="nodeDlg = false">关闭</el-button>
        </template>
      </el-dialog>
    </div>

    <!-- 视图2：可拖拽编辑树（增删节点、改类型/内容） -->
    <div v-show="view === 'edit'">
      <div style="margin-bottom:8px">
        <el-button size="small" type="primary" plain @click="addRoot">+ 顶级节点</el-button>
        <el-button size="small" @click="save">保存结构</el-button>
      </div>
      <el-tree ref="treeRef" :data="editTree" node-key="uid" draggable show-arrow
               :allow-drop="() => true" :props="{ label: 'title' }" highlight-current>
        <template #default="{ data }">
          <div class="tnode">
            <el-tag size="small" :color="typeColor(data.node_type)" effect="dark"
                    style="border:none;color:#fff">{{ typeName(data.node_type) }}</el-tag>
            <el-input v-model="data.title" size="small" style="width:190px" placeholder="节点标题" />
            <el-select v-model="data.node_type" size="small" style="width:104px">
              <el-option v-for="(n, k) in TYPES" :key="k" :label="n" :value="k" />
            </el-select>
            <el-button size="small" text type="primary" @click="editContent(data)">内容</el-button>
            <el-button size="small" text type="success" @click="addChild(data)">+子</el-button>
            <el-button size="small" text type="danger" @click="remove(data)">删</el-button>
            <el-tag v-if="data.time_start" size="small" type="info">{{ Math.round(data.time_start) }}s</el-tag>
          </div>
        </template>
      </el-tree>
      <el-dialog v-model="dlg" title="编辑节点教学内容" width="620px">
        <el-input v-model="cur.content" type="textarea" :rows="8" placeholder="清洗后的规范教学内容…" />
        <template #footer><el-button type="primary" @click="dlg = false">确定</el-button></template>
      </el-dialog>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, nextTick, onMounted } from 'vue'
import * as echarts from'echarts'
import { ElMessageBox } from'element-plus'
import ZgIcon from '@/components/ZgIcon.vue'

const props = defineProps({
  tree: { type: Array, default: () => [] },
  filling: { type: Boolean, default: false },   // DeepSeek 内容填充进行中
  title: { type: String, default:'知识框架' }
})
const emit = defineEmits(['save','seek-video'])

const TYPES = { intro:'导入案例', definition:'核心定义', principle:'原理', example:'例题', pitfall:'易错点', summary:'总结', section:'章节' }
const COLORS = { intro:'#22c55e', definition:'#3b82f6', principle:'#8b5cf6', example:'#f59e0b', pitfall:'#ef4444', summary:'#06b6d4', section:'#64748b' }
const typeName = k => TYPES[k] ||'章节'
const typeColor = k => COLORS[k] ||'#64748b'

const view = ref('chart')
const chartEl = ref(null)
const editTree = ref([])
const dlg = ref(false)
const cur = ref({})
const nodeDlg = ref(false)
const curNode = ref({})
let chart = null, uidSeq = 1
let nodeIndex = new Map()   // chart节点name → 原始node，点击弹窗查详情用

function decorate(nodes) {
  return (nodes || []).map(n => ({
    ...n, uid: uidSeq++, children: decorate(n.children || [])
  }))
}

function toEchart(node) {
  const name = (node.title ||'').slice(0, 20) ||'未命名'
  nodeIndex.set(name, node)
  return {
    name,
    // 已填充内容的节点加粗+实心，未填充空心——"框架先出、内容后填"可视化
    itemStyle: { color: typeColor(node.node_type), borderColor: typeColor(node.node_type) },
    symbolSize: node.content ? 16 : 11,
    label: node.content ? { fontWeight: 600 } : {},
    children: (node.children || []).map(toEchart)
  }
}

function render() {
  nextTick(() => {
    if (!chart && chartEl.value) chart = echarts.init(chartEl.value)
    if (!chart) return
    nodeIndex = new Map()
    chart.setOption({
      // 思维导图式缩放平移（知识节点多时可自由浏览）
      dataZoom: [{ type:'inside', zoomOnMouseWheel: true, moveOnMouseMove: true }],
      tooltip: { formatter: p => `${p.name}<br/><span style="font-size: 13px;color:#94a3b8">${nodeIndex.get(p.name)?.content ?'点击查看详细内容' :'内容填充中…'}</span>` },
      series: [{
        type:'tree', roam: true, orient:'LR',
        data: [{ name: props.title, children: props.tree.map(toEchart) }],
        top: 10, left: 80, bottom: 10, right: 200, symbolSize: 12,
        label: { position:'right', verticalAlign: "middle", fontSize: 15, color:'#1f2937' },
        leaves: { label: { position:'right' } }, expandLevel: 3,
        lineStyle: { color:'#94a8d0', width: 1.4 }
      }]
    }, true)
    chart.off('click')
    chart.on('click', p => {
      const n = nodeIndex.get(p.name)
      if (n) { curNode.value = n; nodeDlg.value = true }
    })
    chart.resize()
  })
}

onMounted(render)
watch(() => props.tree, t => { editTree.value = decorate(t); render() }, { deep: false, immediate: true })

function addRoot() { editTree.value.push({ uid: uidSeq++, title:'新章节', node_type:'section', content:'', children: [] }) }
function addChild(d) { d.children = d.children || []; d.children.push({ uid: uidSeq++, title:'新知识点', node_type:'definition', content:'', children: [] }) }
function editContent(d) { cur.value = d; dlg.value = true }
function remove(d) {
  const walk = arr => {
    const i = arr.indexOf(d)
    if (i >= 0) { arr.splice(i, 1); return true }
    return arr.some(x => walk(x.children || []))
  }
  walk(editTree.value)
}
function clean(nodes) {
  return nodes.map(n => ({ title: n.title, node_type: n.node_type, content: n.content,
    time_start: n.time_start || 0, time_end: n.time_end || 0, tags: n.tags || [],
    hints: n.hints || [],   // 编辑保存必须保留框架关键词，回传丢失会破坏填充链路
    children: clean(n.children || []) }))
}
function save() { emit('save', clean(editTree.value)) }
</script>

<style scoped>
.tnode { display: flex; align-items: center; gap: 6px; padding: 2px 0; }
.hint-bar { font-size: 14px; color: #64748b; margin-top: 6px; }
.nd-head { display: flex; gap: 6px; align-items: center; margin-bottom: 10px; flex-wrap: wrap; }
.nd-hints { font-size: 14px; color: #64748b; margin-bottom: 10px; }
.nd-content { white-space: pre-wrap; line-height: 1.8; color: #334155; font-size: 14px;
  background: #f8fafc; border-radius: 8px; padding: 12px 14px; max-height: 320px; overflow: auto; }
</style>
