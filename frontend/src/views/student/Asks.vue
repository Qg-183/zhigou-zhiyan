<template>
  <!-- 我的答疑：不懂的知识点上报老师 → 老师审核生成专属讲解视频 → 在这里看 -->
  <div class="zg-fill-page">
    <h2 class="zg-page-title">我的答疑</h2>
    <p class="zg-page-sub">把没听懂的问题告诉老师，老师审核后会专门为它做一期讲解视频</p>

    <div class="zg-card">
      <div class="submit">
        <el-input v-model="q" type="textarea" :rows="2" maxlength="400" show-word-limit
                  placeholder="例如：归并排序合并时为什么需要额外数组？直接用原数组覆盖不行吗？" />
        <div class="sub-row">
          <span class="tip"><ZgIcon name="bulb" /> 也可以在右下角 AI 助手里问完问题后点「请老师讲解」直接上报</span>
          <el-button type="primary" :disabled="q.trim().length < 4" :loading="busy" @click="submit">
            <ZgIcon name="hand" /> 上报给老师
          </el-button>
        </div>
      </div>
    </div>

    <div class="zg-card" style="margin-top:14px">
      <b>我的申请（{{ rows.length }}）</b>
      <el-table :data="rows" size="small" style="margin-top:10px" max-height="420">
        <el-table-column prop="question" label="问题" min-width="220" show-overflow-tooltip />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="stTag(row.status)">{{ stName(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="提交时间" width="110" />
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button v-if="row.video_ready" size="small" text type="primary"
                       @click="$router.push(`/student/learn/${row.lecture_id}`)">▶ 看讲解视频</el-button>
            <span v-else-if="row.status === 'rejected'" class="rej" :title="row.note">
              原因：{{ row.note || '老师未说明' }}
            </span>
            <span style="flex:1"></span>
            <el-popconfirm v-if="['pending', 'rejected'].includes(row.status)" title="删除这条申请？"
                           @confirm="del(row.id)">
              <template #reference><el-button size="small" text type="danger">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!rows.length" description="还没有提交过问题 · 学习中有不懂就来这里问" :image-size="60" />
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from'element-plus'
import { askApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'

const q = ref(''); const rows = ref([]); const busy = ref(false)
const stName = s => ({ pending:'等待老师', accepted:'制作中', rejected:'未通过', done:'可观看' }[s] || s)
const stTag = s => ({ pending:'info', accepted:'warning', rejected:'danger', done:'success' }[s] ||'')

async function load() { rows.value = await askApi.list() }
onMounted(load)
async function submit() {
  busy.value = true
  try {
    await askApi.create({ question: q.value.trim(), source:'manual' })
    q.value =''
    ElMessage.success('已上报给老师，视频做好会在这里出现')
    await load()
  } finally { busy.value = false }
}
async function del(id) { await askApi.del(id); load() }
</script>

<style scoped>
.submit { display: flex; flex-direction: column; gap: 10px; }
.sub-row { display: flex; justify-content: space-between; align-items: center; }
.tip { font-size: 13px; color: #94a3b8; }
.rej { font-size: 13px; color: #dc2626; max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: inline-block; vertical-align: middle; }
</style>
