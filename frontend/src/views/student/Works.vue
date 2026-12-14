<template>
  <!-- 页面13 学生作品管理页：自己生成的PPT/视频列表，预览、分享、教师点评 -->
  <div class="zg-fill-page">
    <h2 class="zg-page-title">我的费曼作品</h2>
    <p class="zg-page-sub">把薄弱知识讲出来才是真掌握 · 生成中的作品可去「生成任务」查看进度</p>

    <!-- 作品生成后继续推进闭环，而不是停在列表 -->
    <div v-if="works.length" class="zg-next">
      <div class="nz-txt">
        <b>下一步：</b>作品已进入教师点评队列；趁热打铁，回薄弱清单用变式练习检验自己是否真的掌握。
      </div>
      <div class="nz-acts">
        <el-button size="small" @click="$router.push('/student/weakness')">继续攻克薄弱点</el-button>
        <el-button size="small" type="primary" @click="$router.push('/student')">回学习首页</el-button>
      </div>
    </div>

    <el-row class="zg-fill-panels" :gutter="16">
      <el-col :span="16">
        <div class="zg-card">
          <el-table :data="works" size="default">
            <el-table-column prop="title" label="作品" show-overflow-tooltip min-width="200" />
            <el-table-column label="PPT" width="110">
              <template #default="{ row }">
                <el-button v-if="row.ppt_id" size="small" text type="primary" @click="viewPpt(row)">查看</el-button>
                <span v-else style="color:#94a3b8">生成中…</span>
              </template>
            </el-table-column>
            <el-table-column label="讲解视频" width="130">
              <template #default="{ row }">
                <el-button v-if="row.video_url" size="small" text type="success" @click="$router.push(`/student/learn/${row.lecture_id}`)">▶ 播放</el-button>
                <span v-else style="color:#94a3b8">{{ row.lecture_id ? '渲染中' : '未生成' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="教师点评" width="200">
              <template #default="{ row }">
                <el-tag v-if="row.review_status === 'pending'" size="small" type="warning">待点评</el-tag>
                <span v-else class="cmt" :title="row.teacher_comment"><ZgIcon name="chatb" /> {{ row.teacher_comment || '已点评' }}</span>
                <el-button v-if="row.annotations?.length" size="small" text type="warning"
                           @click="openAnn(row)">批注 {{ row.annotations.length }}</el-button>
              </template>
            </el-table-column>
            <el-table-column prop="created_at" label="时间" width="110" />
            <el-table-column label="操作" width="150">
              <template #default="{ row }">
                <el-button size="small" @click="share(row)"><ZgIcon name="link" /> 分享</el-button>
                <el-popconfirm title="删除该作品？关联的PPT与视频文件一并删除。" width="240"
                               @confirm="del(row.id)">
                  <template #reference><el-button size="small" text type="danger">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="!works.length" :image-size="70">
            <template #description>
              还没有作品 —— 去<b style="color:#b45309">薄弱知识清单</b>勾选知识点，一键生成你的讲解视频！
            </template>
            <el-button type="warning" @click="$router.push('/student/weakness')">前往清单 →</el-button>
          </el-empty>
        </div>
      </el-col>

      <el-col :span="8">
        <div v-if="preview" class="zg-card">
          <b>作品预览</b>
          <PptPreview v-if="previewPages.length" :pages="previewPages" :subject="previewSubject" />
        </div>
        <div v-else class="zg-card tipbox">
          <b><ZgIcon name="bulb" /> 费曼学习法</b>
          <p>当你能够把一个薄弱知识点用自己的话讲清楚、做成视频，
             说明你真正掌握了它。教师会在后台查看并点评你的作品。</p>
          <el-divider />
          <b><ZgIcon name="chart" /> 闭环路径</b>
          <el-steps direction="vertical" :active="4" size="small">
            <el-step title="观看教师讲解视频 + 完成习题" />
            <el-step title="系统生成薄弱知识清单" />
            <el-step title="勾选清单 → 生成我的PPT" />
            <el-step title="生成我的讲解视频（费曼输出）" />
            <el-step title="教师查看点评" />
          </el-steps>
        </div>
      </el-col>
    </el-row>

    <el-dialog v-model="annDlg" :title="`教师时间轴批注 · ${annWork?.title || ''}`" width="540px">
      <el-empty v-if="!annWork?.annotations?.length" description="暂无时间轴批注" :image-size="50" />
      <div v-for="(a, i) in annWork?.annotations || []" :key="i" class="ann-row">
        <span class="ann-time">{{ fmtSec(a.sec) }}</span>
        <span class="ann-text">{{ a.text }}</span>
        <el-button v-if="annWork?.lecture_id" size="small" text type="primary"
                   @click="$router.push(`/student/learn/${annWork.lecture_id}`)">去视频</el-button>
      </div>
      <div v-if="annWork?.teacher_comment" class="ann-cmt">
        <b>教师评语：</b>{{ annWork.teacher_comment }}
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from'element-plus'
import PptPreview from'@/components/PptPreview.vue'
import { workApi, pptApi } from'@/api'
import ZgIcon from '@/components/ZgIcon.vue'

const works = ref([]); const preview = ref(null)
const previewPages = ref([]); const previewSubject = ref('cs')
const annDlg = ref(false), annWork = ref(null)

function openAnn(row) { annWork.value = row; annDlg.value = true }
const fmtSec = s => `${Math.floor((s || 0) / 60)}:${String(Math.floor((s || 0) % 60)).padStart(2, '0')}`

onMounted(load)
async function load() { works.value = await workApi.list() }

async function del(id) {
  await workApi.del(id)
  ElMessage.success('作品已删除')
  load()
}
async function viewPpt(w) {
  const p = await pptApi.get(w.ppt_id)
  preview.value = p; previewPages.value = p.pages; previewSubject.value = p.template
}
function share(w) {
  const url = `${location.origin}/student/learn/${w.lecture_id}`
  navigator.clipboard?.writeText(url)
  ElMessage.success('分享链接已复制：' + url)
}
</script>

<style scoped>
.cmt { font-size: 14px; color: #7c3aed; display: inline-block; max-width: 160px;
       overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: middle; }
.tipbox p { font-size: 14.5px; color: #475569; line-height: 1.9; }
.zg-next { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px;
  padding: 10px 14px; background: #fffaf0; border: 1px solid #fde68a; border-radius: 12px; }
.nz-txt { flex: 1; min-width: 220px; font-size: 13.5px; color: #92400e; }
.nz-acts { display: flex; gap: 8px; }
.ann-row { display: flex; align-items: flex-start; gap: 10px; padding: 8px; border-radius: 8px; background: #f8fafc; margin-bottom: 6px; }
.ann-time { flex: none; font-variant-numeric: tabular-nums; color: var(--zg-primary); font-weight: 600; font-size: 13px; }
.ann-text { flex: 1; font-size: 13.5px; color: #334155; line-height: 1.6; overflow-wrap: anywhere; }
.ann-cmt { margin-top: 12px; padding: 10px; border-radius: 8px; background: #f5f3ff; font-size: 13.5px; color: #4c1d95; line-height: 1.7; }
</style>
