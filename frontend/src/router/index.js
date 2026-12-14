/* 路由：登录页独立，业务页统一套 MainLayout（左侧导航+右侧内容区）
   meta.roles 实现 教师端/学生端/管理员端 权限隔离 */
import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes = [
  { path: '/', redirect: '/login' },
  { path: '/login', name: '登录注册', component: () => import('@/views/Login.vue'), meta: { public: true } },
  {
    path: '/', component: () => import('@/layouts/MainLayout.vue'),
    children: [
      // ------- 教师端 -------
      { path: 'teacher', name: '教师仪表盘', component: () => import('@/views/teacher/Dashboard.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/courses', name: '课程管理', component: () => import('@/views/teacher/Courses.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/ppt-generate', name: 'PPT生成', component: () => import('@/views/teacher/PptGenerate.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/prepare', name: '知识点备课', component: () => import('@/views/teacher/Prepare.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/video-parse', name: '授课视频解析', component: () => import('@/views/teacher/VideoParse.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/ppt/:id', name: 'PPT在线编辑', component: () => import('@/views/teacher/PptEditor.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/lecture', name: '视频生成配置', component: () => import('@/views/teacher/LectureGen.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/quiz/:id?', name: '习题管理', component: () => import('@/views/teacher/QuizManage.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/board', name: '班级学情看板', component: () => import('@/views/teacher/ClassBoard.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/board/student/:id', name: '看板学生详情', component: () => import('@/views/teacher/BoardStudent.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/graph', name: '知识图谱', component: () => import('@/views/teacher/GraphView.vue'), meta: { roles: ['teacher', 'admin', 'student'] } },
      { path: 'teacher/review', name: '内容审查', component: () => import('@/views/teacher/ReviewQueue.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/micro', name: '批量微课', component: () => import('@/views/teacher/MicroLessons.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'teacher/asks', name: '答疑审核', component: () => import('@/views/teacher/AskReview.vue'), meta: { roles: ['teacher', 'admin'] } },
      // ------- 学生端 -------
      { path: 'student', name: '学生首页', component: () => import('@/views/student/Dashboard.vue'), meta: { roles: ['student'] } },
      { path: 'student/graph', name: '课程知识图谱', component: () => import('@/views/teacher/GraphView.vue'), meta: { roles: ['student'] } },
      { path: 'student/learn/:lid', name: '视频学习', component: () => import('@/views/student/VideoLearn.vue'), meta: { roles: ['student', 'teacher', 'admin'] } },
      { path: 'student/quiz/:qid', name: '习题作答', component: () => import('@/views/student/QuizDo.vue'), meta: { roles: ['student'] } },
      { path: 'student/weakness', name: '薄弱知识清单', component: () => import('@/views/student/Weakness.vue'), meta: { roles: ['student'] } },
      { path: 'student/handwriting', name: '手写笔记识别', component: () => import('@/views/student/Handwriting.vue'), meta: { roles: ['student', 'teacher', 'admin'] } },
      { path: 'student/works', name: '我的作品', component: () => import('@/views/student/Works.vue'), meta: { roles: ['student'] } },
      { path: 'student/asks', name: '我的答疑', component: () => import('@/views/student/Asks.vue'), meta: { roles: ['student'] } },
      // ------- 管理员端 -------
      { path: 'admin', name: '管理后台', component: () => import('@/views/admin/Console.vue'), meta: { roles: ['admin'] } },
      { path: 'admin/overview', name: '学情总览', component: () => import('@/views/admin/Overview.vue'), meta: { roles: ['admin'] } },
      // ------- 公共 -------
      { path: 'resources', name: '资源素材库', component: () => import('@/views/Resources.vue'), meta: { roles: ['teacher', 'admin'] } },
      { path: 'tasks', name: '任务中心', component: () => import('@/views/Tasks.vue'), meta: { roles: ['admin'] } }
    ]
  },
  { path: '/:pathMatch(.*)*', redirect: '/login' }
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach((to) => {
  const store = useUserStore()
  if (to.meta.public) return true
  if (!store.token) return '/login'
  if (to.meta.roles && !to.meta.roles.includes(store.role)) return store.home
  return true
})

export default router
