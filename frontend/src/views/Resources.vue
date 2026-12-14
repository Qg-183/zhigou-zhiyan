<template>
  <!-- 公共页 资源素材库：按 学科/知识点/上传人/类型 检索全部产物，可下载 -->
  <div class="zg-fill-page">
    <h2 class="zg-page-title">资源素材库</h2>
    <p class="zg-page-sub">原授课视频 · PPT · 讲解视频 · 习题 · 清单 · 学生作品 统一索引</p>

    <div class="zg-card">
      <div class="filters">
        <el-select v-model="f.res_type" placeholder="资源类型" clearable style="width:150px">
          <el-option v-for="(n, k) in TYPES" :key="k" :label="n" :value="k" />
        </el-select>
        <el-select v-model="f.subject" placeholder="学科" clearable style="width:120px">
          <el-option label="计算机" value="计算机" /><el-option label="数学" value="数学" />
          <el-option label="物理" value="物理" /><el-option label="化学" value="化学" />
        </el-select>
        <el-input v-model="f.tag" placeholder="知识点标签" clearable style="width:160px" />
        <el-input v-model="f.owner" placeholder="上传人" clearable style="width:130px" />
        <el-input v-model="f.keyword" placeholder="名称搜索" clearable style="width:180px" @keyup.enter="load" />
        <el-button type="primary" @click="load">检索</el-button>
        <el-button @click="sem"><ZgIcon name="magnet" /> 语义检索(向量库)</el-button>
      </div>

      <el-table :data="rows" size="small" style="margin-top:12px">
        <el-table-column prop="res_type" label="类型" width="110">
          <template #default="{ row }"><el-tag size="small">{{ TYPES[row.res_type] }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="name" label="名称" min-width="200" show-overflow-tooltip />
        <el-table-column prop="subject" label="学科" width="80" />
        <el-table-column prop="tag" label="知识点" width="140" show-overflow-tooltip />
        <el-table-column prop="owner" label="上传人" width="90" />
        <el-table-column label="大小" width="90">
          <template #default="{ row }">{{ kb(row.size) }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="120" />
        <el-table-column label="操作" width="170">
          <template #default="{ row }">
            <el-button v-if="row.view_route" size="small" text type="success" @click="$router.push(row.view_route)">查看</el-button>
            <el-button v-else-if="row.openable" size="small" text type="primary" @click="open(row)">打开/下载</el-button>
            <el-tooltip v-else content="源文件已不存在（历史遗留记录）" placement="top">
              <el-button size="small" text disabled>文件缺失</el-button>
            </el-tooltip>
            <el-popconfirm title="删除该资源？关联数据（题目/作答/文件）一并删除，不可恢复。" width="260"
                           @confirm="del(row.id)">
              <template #reference><el-button size="small" text type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="semDlg" title="向量语义检索（Chroma 本地）" width="620px">
      <el-input v-model="query" placeholder="用自然语言找教学素材，如：时间复杂度的例题" @keyup.enter="doSearch">
        <template #append><el-button @click="doSearch">检索</el-button></template>
      </el-input>
      <div v-for="h in hits" :key="h.id" class="hit">
        <el-tag size="small" type="info">{{ h.meta.kind }} · {{ (h.score * 100).toFixed(0) }}%</el-tag>
        <b>{{ h.meta.title }}</b>
        <p>{{ h.text.slice(0, 120) }}</p>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from'element-plus'
import { resourceApi, tagApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'
import { openSingleWindow } from '@/utils/singleWindow'

const TYPES = { video:'授课视频', pptx:'PPT文件', lecture_video:'讲解视频', quiz:'习题', weakness:'知识清单', work:'学生作品', audio:'音频', image:'图片', outline:'大纲/素材' }
const f = reactive({ res_type:'', subject:'', tag:'', owner:'', keyword:'' })
const rows = ref([])
const semDlg = ref(false); const query = ref(''); const hits = ref([])

onMounted(load)
async function load() { rows.value = await resourceApi.list({ ...f }) }
function open(r) { openSingleWindow(r.url) }
async function del(id) {
  await resourceApi.del(id)
  ElMessage.success('资源已删除')
  load()
}
const kb = b => b > 1048576 ? (b / 1048576).toFixed(1) +'M' : b > 1024 ? (b / 1024).toFixed(0) +'K' :'-'
function sem() { semDlg.value = true }
async function doSearch() { hits.value = await tagApi.search({ query: query.value, top_k: 8 }) }
</script>

<style scoped>
.filters { display: flex; gap: 10px; flex-wrap: wrap; }
.hit { border-bottom: 1px dashed var(--zg-border); padding: 8px 2px; font-size: 14.5px; }
.hit p { color: #64748b; margin: 4px 0 0; }
</style>
