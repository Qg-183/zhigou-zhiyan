<template>
  <!-- 内容审查页（Verity）：拦截/存疑声明待审 + 教师裁决 -->
  <div>
    <div class="head">
      <div>
        <h2 class="zg-page-title">内容审查队列</h2>
        <p class="zg-page-sub">Verity 对照教材知识库审查讲稿 · block=与教材冲突(学生端提示审核中) · flag=表述存疑待确认</p>
      </div>
      <el-button size="small" @click="load"><ZgIcon name="refresh" /> 刷新</el-button>
    </div>

    <WorkflowStepper current="review" />

    <el-empty v-if="!rows.length" description="队列干净——暂无待审内容" :image-size="70">
      <el-button size="small" @click="$router.push('/teacher/prepare')">去备课生成内容</el-button>
      <el-button size="small" type="primary" @click="$router.push('/teacher/lecture')">去生成讲解视频</el-button>
    </el-empty>
    <div v-for="r in rows" :key="r.id" class="zg-card item" :class="r.verdict">
      <div class="ih">
        <el-tag :type="r.verdict === 'block' ? 'danger' : 'warning'" size="small">
          <template v-if="r.verdict === 'block'"><ZgIcon name="block" /> 拦截</template>
          <template v-else><ZgIcon name="warn" /> 存疑</template>
        </el-tag>
        <b>{{ r.claim }}</b>
        <span class="meta">{{ r.target_title }} · {{ r.created_at }} · 置信 {{ Math.round(r.confidence * 100) }}%</span>
      </div>
      <p class="reason"><ZgIcon name="search" /> {{ r.reason }}</p>
      <div v-if="r.evidence.length" class="ev">
        <span class="evl">教材证据：</span>{{ r.evidence[0].quote }}
      </div>
      <div v-if="r.rewrite" class="rw"><ZgIcon name="edit" /> AI建议改为：<b>{{ r.rewrite }}</b></div>
      <div class="acts">
        <el-button size="small" type="primary" @click="verdict(r, 'confirm')">采纳改写</el-button>
        <el-button size="small" @click="verdict(r, 'fix')">我已在课件手改</el-button>
        <el-button size="small" text type="info" @click="verdict(r, 'reject')">误拦，放行</el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from'element-plus'
import { verityApi } from'@/api'
import WorkflowStepper from '@/components/WorkflowStepper.vue'
import ZgIcon from '@/components/ZgIcon.vue'

const rows = ref([])
async function load() { rows.value = await verityApi.queue() }
onMounted(load)
async function verdict(r, action) {
  await verityApi.verdict({ review_id: r.id, action })
  ElMessage.success({ confirm:'已采纳，可对该页重新生成讲解', fix:'已记录', reject:'已放行' }[action])
  load()
}
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px; }
.item { margin-bottom: 12px; border-left: 4px solid #f59e0b; }
.item.block { border-left-color: #ef4444; }
.ih { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.ih b { font-size: 15.5px; color: #1e293b; }
.meta { margin-left: auto; font-size: 12.5px; color: #94a3b8; }
.reason { font-size: 14px; color: #475569; margin: 8px 0 4px; }
.ev { font-size: 13px; color: #64748b; background: #f5f8ff; border-radius: 8px; padding: 8px 12px; }
.evl { color: #94a3b8; }
.rw { font-size: 14px; color: #15803d; margin-top: 6px; }
.acts { margin-top: 10px; display: flex; gap: 8px; }
</style>
