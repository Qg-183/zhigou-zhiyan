<template>
  <!-- 主布局：根节点 data-role 驱动全站角色主题色（教师靛蓝/学生青碧/管理员琥珀）。
       左侧分组导航突出当前角色核心功能，头部精简。 -->
  <el-container class="layout" :data-role="store.role" :class="{ narrow }">
    <!-- 窄屏：侧栏转为抽屉，遮罩点击即收起 -->
    <div v-if="narrow && mobileNav" class="nav-mask" @click="mobileNav = false"></div>
    <el-aside :width="collapsed ? '72px' : '248px'" class="aside"
              :class="{ collapsed, 'mobile-open': mobileNav }">
      <div class="brand">
        <div class="logo">
          <BrandMark :size="36" />
          <span v-show="!collapsed" class="lword">智构<span>知演</span></span>
        </div>
        <div v-show="!collapsed" class="role-pill" :class="store.role">
          <el-icon :size="14"><component :is="roleIcon" /></el-icon>
          {{ roleLabel }}
        </div>
      </div>

      <el-scrollbar class="nav">
        <el-menu :default-active="$route.path" :collapse="collapsed && !narrow" :collapse-transition="false" router class="menu">
          <template v-for="grp in menus" :key="grp.title">
            <div v-show="!collapsed" class="grp">{{ grp.title }}</div>
            <el-menu-item v-for="item in grp.items" :key="item.path" :index="item.path">
              <el-icon :size="18"><component :is="item.icon" /></el-icon>
              <template #title><span>{{ item.name }}</span></template>
            </el-menu-item>
          </template>
        </el-menu>
      </el-scrollbar>

      <div class="aside-foot" :title="collapsed ? '多智能体协同引擎运行中' : ''">
        <span class="fdot"></span>
        <span v-show="!collapsed">{{ store.role === 'student' ? '学习闭环 · 费曼输出' : '备课 · 讲解 · 检测 · 闭环' }}</span>
      </div>
    </el-aside>

    <el-container class="main-wrap">
      <el-header class="header">
        <div class="header-left">
          <el-button text class="collapse-btn" @click="toggleNav"
                     :title="narrow ? (mobileNav ? '收起导航' : '展开导航') : (collapsed ? '展开侧边栏' : '收起侧边栏')">
            <el-icon :size="19"><component :is="narrow ? 'Menu' : (collapsed ? 'Expand' : 'Fold')" /></el-icon>
          </el-button>
          <div class="crumb">{{ $route.name }}</div>
        </div>
        <div class="right">
          <TaskTray />
          <el-popover placement="bottom-end" :width="300" trigger="hover">
            <template #reference>
              <div class="agent-pill">
                <span class="agent-dot"></span>
                <span>5-Agent 协同引擎</span>
              </div>
            </template>
            <div class="agent-pop">
              <div class="agent-pop-title">多智能体协同架构</div>
              <div class="agent-row"><span class="ab badge-luna">Luna</span><span>课程规划 · 知识图谱 DAG</span></div>
              <div class="agent-row"><span class="ab badge-prism">Prism</span><span>可视化渲染 · Manim 动态板书</span></div>
              <div class="agent-row"><span class="ab badge-sage">Sage</span><span>测评诊断 · 分层自适应学习</span></div>
              <div class="agent-row"><span class="ab badge-verity">Verity</span><span>内容校验 · 证据链裁决</span></div>
              <div class="agent-row"><span class="ab badge-juno">Juno</span><span>教师后台 · 学情解读与微课</span></div>
            </div>
          </el-popover>

          <div class="user">
            <span class="avatar">{{ (store.user?.display_name || store.user?.username || '?').slice(0, 1) }}</span>
            <span class="name">{{ store.user?.display_name || store.user?.username }}</span>
          </div>
          <el-button text class="logout" @click="logout">
            <el-icon style="margin-right:4px"><SwitchButton /></el-icon>退出
          </el-button>
        </div>
      </el-header>
      <el-main class="main"><router-view /></el-main>
    </el-container>

    <!-- 全局 AI 助手悬浮组件（默认收起，右下角可拖拽；身份随登录态自动切换） -->
    <AiAssistant />
  </el-container>
</template>

<script setup>
import { computed, ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import AiAssistant from '@/components/AiAssistant.vue'
import TaskTray from '@/components/TaskTray.vue'
import BrandMark from '@/components/BrandMark.vue'

const store = useUserStore()
const route = useRoute()
const router = useRouter()
const collapsed = ref(false)

/* 窄屏（<992px）：侧栏改抽屉，避免挤占内容区 */
const narrow = ref(false)
const mobileNav = ref(false)
let mq = null
function onViewport(e) {
  narrow.value = e.matches
  if (!e.matches) mobileNav.value = false
}
onMounted(() => {
  mq = window.matchMedia('(max-width: 991px)')
  narrow.value = mq.matches
  mq.addEventListener('change', onViewport)
})
onBeforeUnmount(() => mq?.removeEventListener('change', onViewport))
function toggleNav() {
  if (narrow.value) mobileNav.value = !mobileNav.value
  else collapsed.value = !collapsed.value
}
watch(() => route.path, () => { mobileNav.value = false })

/* 分组导航：把散落入口按"角色 → 场景 → 操作"层级归拢 */
const MENUS = {
  teacher: [
    { title: '总览', items: [
      { path: '/teacher', name: '教学仪表盘', icon: 'Odometer' },
      { path: '/teacher/graph', name: '知识图谱', icon: 'Share' },
      { path: '/teacher/board', name: '班级学情看板', icon: 'DataAnalysis' }] },
    { title: '内容生产', items: [
      { path: '/teacher/courses', name: '课程管理', icon: 'Collection' },
      { path: '/teacher/ppt-generate', name: 'PPT生成', icon: 'Document' },
      { path: '/teacher/prepare', name: '知识点备课', icon: 'EditPen' },
      { path: '/teacher/video-parse', name: '授课视频解析', icon: 'VideoCamera' },
      { path: '/teacher/lecture', name: '视频生成中心', icon: 'Film' },
      { path: '/teacher/micro', name: '批量微课', icon: 'MagicStick' },
      { path: '/teacher/review', name: '内容审查', icon: 'CircleCheck' }] },
    { title: '检测与沉淀', items: [
      { path: '/teacher/quiz', name: '习题管理', icon: 'Checked' },
      { path: '/teacher/asks', name: '答疑审核', icon: 'ChatDotSquare' },
      { path: '/resources', name: '资源素材库', icon: 'FolderOpened' }] }
  ],
  student: [
    { title: '我的学习', items: [
      { path: '/student', name: '学习首页', icon: 'Odometer' },
      { path: '/student/graph', name: '课程知识图谱', icon: 'Share' },
      { path: '/student/weakness', name: '薄弱知识清单', icon: 'Aim' },
      { path: '/student/asks', name: '我的答疑', icon: 'ChatDotSquare' }] },
    { title: '输入与输出', items: [
      { path: '/student/handwriting', name: '手写笔记识别', icon: 'Camera' },
      { path: '/student/works', name: '我的费曼作品', icon: 'Star' }] }
  ],
  admin: [
    { title: '平台管理', items: [
      { path: '/admin', name: '管理控制台', icon: 'Setting' },
      { path: '/admin/overview', name: '学情总览', icon: 'DataAnalysis' }] },
    { title: '资源与任务', items: [
      { path: '/resources', name: '资源库', icon: 'FolderOpened' },
      { path: '/tasks', name: '全部任务', icon: 'List' }] }
  ]
}
const menus = computed(() => MENUS[store.role] || [])
const roleLabel = computed(() => ({ teacher: '教师端', student: '学生端', admin: '管理员端' }[store.role]))
const roleIcon = computed(() => ({ teacher: 'EditPen', student: 'Reading', admin: 'Setting' }[store.role]))

function logout() { store.logout(); router.push('/login') }
</script>

<style scoped lang="scss">
.layout { height: 100vh; height: 100dvh; }
.aside {
  background: linear-gradient(180deg, #0f1533 0%, #151c42 100%);
  border-right: 1px solid rgba(255,255,255,.06);
  display: flex; flex-direction: column; color: #c7d2fe;
  transition: width 0.24s cubic-bezier(0.4, 0, 0.2, 1);
  overflow: hidden;
}
.aside.collapsed .brand { padding: 20px 0 14px; display: flex; justify-content: center; }
.brand { padding: 22px 20px 14px; }
.logo { color: #fff; font-size: 22px; font-weight: 800; letter-spacing: 2px;
  display: flex; align-items: center; gap: 10px; }
.logo .lword span { color: #8fb5ff; }
.role-pill { display: inline-flex; align-items: center; gap: 6px; margin-top: 13px;
  font-size: 12.5px; font-weight: 600; padding: 4px 12px; border-radius: 999px;
  background: rgba(255,255,255,.08); color: #cbd5f5; }
.role-pill.teacher { color: #c7d2fe; }
.role-pill.student { color: #99f6e4; }
.role-pill.admin   { color: #fde68a; }

.nav { flex: 1; }
.menu { background: transparent; border-right: none; padding: 4px 12px 12px; }
.aside.collapsed .menu { padding: 4px 10px 12px; }
.grp { font-size: 11.5px; letter-spacing: 1.5px; color: #5f6ea8; font-weight: 700;
  padding: 16px 12px 6px; text-transform: uppercase; }
:deep(.el-menu-item) {
  margin: 3px 0; border-radius: 11px; height: 46px; line-height: 46px;
  color: #aab6e0; font-size: 16px; display: flex; align-items: center;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
:deep(.el-menu-item span) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
:deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, var(--zg-primary), rgba(255,255,255,.14)) !important;
  color: #fff !important; font-weight: 700; }
:deep(.el-menu-item:hover) { background: rgba(255,255,255,.07) !important; color: #fff !important; }

.aside-foot { padding: 14px 20px; color: #6d7bb5; font-size: 12.5px;
  border-top: 1px solid rgba(255,255,255,.07); display: flex; align-items: center; gap: 8px; }
.fdot { width: 7px; height: 7px; border-radius: 50%; background: var(--zg-primary-2); box-shadow: 0 0 8px var(--zg-primary-2); }

.header { background: rgba(255,255,255,.92); backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--zg-border);
  display: flex; align-items: center; justify-content: space-between; gap: 14px; height: 64px; padding: 0 24px; }
.header-left { display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1; }
.collapse-btn { padding: 6px; color: var(--zg-text-sub); border-radius: 8px; flex-shrink: 0; }
.collapse-btn:hover { background: var(--zg-bg); color: var(--zg-primary); }
.crumb { font-size: 19px; font-weight: 800; color: var(--zg-text); letter-spacing: .2px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.right { display: flex; align-items: center; gap: 14px; flex-shrink: 0; }
.agent-pill {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 5px 12px; border-radius: 999px; font-size: 13px; font-weight: 600;
  background: var(--zg-primary-soft); color: var(--zg-primary);
  cursor: pointer; transition: all .2s;
  border: 1px solid rgba(79,70,229,.12);
}
.agent-pill:hover { filter: brightness(0.97); transform: translateY(-1px); }
.agent-dot {
  width: 7px; height: 7px; border-radius: 50%; background: #10b981;
  box-shadow: 0 0 0 3px rgba(16,185,129,.2);
}
.agent-pop-title { font-size: 14px; font-weight: 700; color: var(--zg-text); margin-bottom: 10px; }
.agent-row { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--zg-text-sub); padding: 4px 0; }
.ab {
  display: inline-block; min-width: 52px; text-align: center; padding: 2px 6px;
  border-radius: 6px; font-size: 12px; font-weight: 700; color: #fff;
}
.badge-luna { background: #6366f1; }
.badge-prism { background: #0ea5e9; }
.badge-sage { background: #10b981; }
.badge-verity { background: #f59e0b; }
.badge-juno { background: #ec4899; }
.user { display: flex; align-items: center; gap: 10px; }
.avatar { width: 34px; height: 34px; border-radius: 10px; color: #fff; font-weight: 700;
  display: flex; align-items: center; justify-content: center; font-size: 15px;
  background: linear-gradient(145deg, var(--zg-primary-2), var(--zg-primary)); }
.name { font-size: 14.5px; color: #334155; font-weight: 600;
  max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.logout { color: var(--zg-text-sub); }
.main-wrap { min-width: 0; }
.main { background: var(--zg-bg); padding: 20px 26px 0; overflow: hidden; }
/* 固定视口约束：页面根元素占满内容区并贴至浏览器底边；个别超长页面仅页内滚动，
   侧栏/顶栏永不参与滚动（新页面应尽量一屏化：长列表用 max-height） */
.main > * { height: 100%; overflow-y: auto; overflow-x: hidden; scrollbar-width: thin;
  padding-bottom: 12px; }

/* ---------- 窄屏：侧栏变抽屉（<992px）---------- */
.layout.narrow .aside {
  position: fixed; top: 0; bottom: 0; left: 0; z-index: 1200; width: 248px !important;
  transform: translateX(-100%);
  transition: transform .26s var(--zg-ease, cubic-bezier(.22,.61,.36,1));
  box-shadow: 12px 0 40px rgba(15,23,42,.28);
}
.layout.narrow .aside.mobile-open { transform: translateX(0); }
.nav-mask {
  position: fixed; inset: 0; z-index: 1199; background: rgba(15,23,42,.42);
  backdrop-filter: blur(1px); animation: maskIn .2s var(--zg-ease, ease);
}
@keyframes maskIn { from { opacity: 0 } }

@media (max-width: 991px) {
  .header { height: 58px; padding: 0 14px; gap: 10px; }
  .crumb { font-size: 16.5px; }
  .right { gap: 8px; }
  .agent-pill { display: none; }
  .user .name { display: none; }
  .main { padding: 14px 14px 0; }
  .aside-foot { display: none; }
}
@media (max-width: 640px) {
  .header { height: 54px; }
  .logout { display: none; }
}
</style>
