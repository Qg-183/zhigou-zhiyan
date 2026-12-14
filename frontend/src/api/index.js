/* axios 统一封装：自动携带JWT、统一 {code,msg,data} 解包、错误弹提示 */
import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'
import { useUserStore } from '@/stores/user'

const http = axios.create({ baseURL: '/api', timeout: 120000 })

http.interceptors.request.use(cfg => {
  const token = localStorage.getItem('zg_token')
  if (token) cfg.headers.Authorization = `Bearer ${token}`
  return cfg
})

http.interceptors.response.use(
  res => {
    const d = res.data
    if (d && typeof d === 'object' && 'code' in d) {
      if (d.code !== 0) { ElMessage.error(d.msg || '请求失败'); return Promise.reject(d) }
      return d.data
    }
    return d
  },
  err => {
    const status = err.response?.status
    const msg = err.response?.detail?.msg || err.message || '网络错误'
    if (status === 401) {
      useUserStore().logout()
      router.push('/login')
      ElMessage.warning('登录已过期，请重新登录')
    } else ElMessage.error(msg)
    return Promise.reject(err)
  })

/* ---------------- 按模块导出接口（与后端路由一一对应） ---------------- */
export const authApi = {
  login: d => http.post('/auth/login', d),
  register: d => http.post('/auth/register', d),
  me: () => http.get('/auth/me')
}

export const assetApi = {
  list: () => http.get('/assets'),
  addText: d => http.post('/assets/text', d),
  addDoc: form => http.post('/assets/doc', form),
  handwriting: form => http.post('/assets/handwriting', form),
  videoInit: d => http.post('/assets/video/init', d),
  videoChunk: (fileKey, index, blob, onProgress) =>
    http.post(`/assets/video/chunk?file_key=${encodeURIComponent(fileKey)}&index=${index}`,
      blob,
      { headers: { 'Content-Type': 'application/octet-stream' },
        onUploadProgress: e => onProgress && onProgress(e.loaded) }),
  videoMerge: d => http.post('/assets/video/merge', d),
  transcript: id => http.get(`/videos/${id}/transcript`),
  transcribe: id => http.post(`/videos/${id}/transcribe`),
  structure: (id, d) => http.post(`/videos/${id}/structure`, d || {})
}

/* 分片上传 + 断点续传（对应后端 /assets/video/*） */
export const MAX_VIDEO_SECONDS = 3600        // 视频上传时长上限：1 小时
export const MAX_VIDEO_BYTES = 5 * 1024 ** 3 // 视频大小上限：5GB（约 1 小时 1080p 课程录像）

// 本地读取视频时长，避免把超长视频传到后端才被拒绝
function readVideoDuration(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const v = document.createElement('video')
    v.preload = 'metadata'
    const finish = ok => {
      URL.revokeObjectURL(url)
      v.removeAttribute('src')
      if (ok) resolve(v.duration)
      else reject(new Error('无法读取视频时长'))
    }
    v.onloadedmetadata = () => finish(Number.isFinite(v.duration))
    v.onerror = () => finish(false)
    v.src = url
  })
}

export async function chunkUploadVideo(file, onProgress) {
  let duration = 0
  try { duration = await readVideoDuration(file) } catch { duration = 0 }
  if (duration > MAX_VIDEO_SECONDS) {
    throw new Error(`视频时长 ${Math.round(duration / 60)} 分钟，超过 1 小时上限，请裁剪后重新上传`)
  }
  if (file.size > MAX_VIDEO_BYTES) {
    throw new Error(`视频文件 ${(file.size / 1024 ** 3).toFixed(1)}GB，超过 5GB 上限，请压缩后重新上传`)
  }
  const CHUNK = 5 * 1024 * 1024               // 后端 DATA_UPLOAD_MAX_MEMORY_SIZE 已放宽到 20MB
  const hash = `${file.name}_${file.size}`          // Demo指纹：名称+大小
  const fileKey = `${hash}_${file.size}`            // 与后端 init/merge 使用的会话键保持一致
  const init = await assetApi.videoInit({
    filename: file.name, size: file.size, chunk_size: CHUNK, file_hash: hash })
  const total = Math.ceil(file.size / CHUNK)
  const done = new Set(init.uploaded || [])
  if (init.done) return init.asset_id
  for (let i = 0; i < total; i++) {
    if (done.has(i)) continue                        // 断点续传：跳过已传分片
    const blob = file.slice(i * CHUNK, (i + 1) * CHUNK)
    await assetApi.videoChunk(fileKey, i, blob)
    onProgress(Math.round((i + 1) / total * 100))
  }
  const r = await assetApi.videoMerge({ file_key: fileKey })
  return r.asset_id
}

export const outlineApi = {
  list: () => http.get('/outlines'),
  tree: id => http.get(`/outlines/${id}/tree`),
  saveTree: (id, nodes) => http.put(`/outlines/${id}/tree`, { nodes }),
  addNode: (id, d) => http.post(`/outlines/${id}/nodes`, d),
  updNode: (id, d) => http.put(`/nodes/${id}`, d),
  delNode: id => http.delete(`/nodes/${id}`),
  enrich: id => http.post(`/outlines/${id}/enrich`),
  confirm: id => http.post(`/outlines/${id}/confirm`),
  genPptFromOutline: (id, d) => http.post(`/ppts/from-outline/${id}/generate`, d || {}),
  genPptFromAsset: (id, d) => http.post(`/ppts/from-asset/${id}/generate`, d || {})
}

export const pptApi = {
  list: () => http.get('/ppts'),
  get: id => http.get(`/ppts/${id}`),
  update: (id, d) => http.put(`/ppts/${id}`, d),
  updPage: (id, no, d) => http.put(`/ppts/${id}/pages/${no}`, d),
  addPage: (id, d) => http.post(`/ppts/${id}/pages`, d),
  delPage: (id, no) => http.delete(`/ppts/${id}/pages/${no}`),
  render: id => http.post(`/ppts/${id}/render`),
  genQuiz: (id, d) => http.post(`/ppts/${id}/generate-quiz`, d || {}),
  genLecture: (id, d) => http.post(`/ppts/${id}/generate-lecture`, d)
}

export const lectureApi = {
  list: () => http.get('/lectures'),
  get: id => http.get(`/lectures/${id}`),
  script: id => http.get(`/lectures/${id}/script`),
  putScript: (id, p, d) => http.put(`/lectures/${id}/script/${p}`, d),
  rebuild: id => http.post(`/lectures/${id}/rebuild`),
  approveScripts: id => http.post(`/lectures/${id}/approve-scripts`),
  del: id => http.delete(`/lectures/${id}`),
  preview: (id, p) => http.get(`/lectures/${id}/preview/${p}`),
  // 视频学习页笔记（文字 + 截图）
  notes: id => http.get(`/lectures/${id}/notes`),
  addNote: (id, form) => http.post(`/lectures/${id}/notes`, form),
  delNote: nid => http.delete(`/notes/${nid}`)
}

/* 模块4升级：片段缓存 + 增量合成（页级三件套/复用统计/按页重渲） */
export const lessonApi = {
  generate: (pptId, d) => http.post(`/videos/${pptId}/generate`, d),
  estimate: pptId => http.get(`/videos/${pptId}/estimate`),
  status: lvId => http.get(`/videos/${lvId}/status`),
  regenPage: (lvId, page_no, d) => http.post(`/videos/${lvId}/regen-page`, { page_no, ...(d || {}) }),
  cacheStats: () => http.get('/videos/cache/stats'),
  segments: params => http.get('/videos/segments', { params }),
  dropSegment: key => http.delete(`/videos/segments/${key}`)
}

export const quizApi = {
  list: () => http.get('/quizzes'),
  get: id => http.get(`/quizzes/${id}`),
  addQ: (id, d) => http.post(`/quizzes/${id}/questions`, d),
  updQ: (id, d) => http.put(`/quizzes/questions/${id}`, d),
  delQ: id => http.delete(`/quizzes/questions/${id}`),
  publish: (id, d) => http.put(`/quizzes/${id}/publish`, d),
  delQuiz: id => http.delete(`/quizzes/${id}`),
  start: id => http.post(`/quizzes/${id}/start`),
  attempt: aid => http.get(`/quizzes/attempts/${aid}`),
  submit: (aid, d) => http.post(`/quizzes/attempts/${aid}/submit`, d)
}

export const weaknessApi = {
  my: () => http.get('/weakness'),
  rebuild: () => http.post('/weakness/rebuild'),
  edit: (id, d) => http.put(`/weakness/${id}`, d),
  del: id => http.delete(`/weakness/${id}`)
}

/* 学生板块：手写笔记智能识别 + 模型微调闭环 */
export const hwApi = {
  recognize: form => http.post('/hw/notes', form),
  list: () => http.get('/hw/notes'),
  detail: id => http.get(`/hw/notes/${id}`),
  del: id => http.delete(`/hw/notes/${id}`),
  confirm: (id, d) => http.post(`/hw/notes/${id}/confirm`, d),
  importNote: (id, d) => http.post(`/hw/notes/${id}/import`, d),
  modelStatus: () => http.get('/hw/model-status'),
  finetune: () => http.post('/hw/finetune')
}

export const workApi = {
  generate: d => http.post('/works/generate', d),
  list: () => http.get('/works'),
  review: (id, d) => http.post(`/works/${id}/review`, d),
  del: id => http.delete(`/works/${id}/review`)
}

export const resourceApi = {
  list: params => http.get('/resources', { params }),
  stats: () => http.get('/resources/stats'),
  del: id => http.delete(`/resources/${id}`)
}

export const tagApi = {
  list: subject => http.get('/tags', { params: { subject } }),
  add: d => http.post('/tags', d),
  search: d => http.post('/tags/search', d),
  graph: () => http.get('/tags/graph')
}

export const taskApi = {
  get: id => http.get(`/tasks/${id}`),
  list: (scope) => http.get('/tasks', { params: scope ? { scope } : {} }),
  cancel: id => http.post(`/tasks/${id}/cancel`)
}

export const statsApi = {
  teacher: () => http.get('/stats/teacher'),
  classBoard: () => http.get('/stats/class-board'),
  boardStudent: id => http.get(`/stats/board/student/${id}`),
  student: () => http.get('/stats/student')
}

export const adminApi = {
  users: () => http.get('/admin/users'),
  overview: params => http.get('/admin/overview', { params }),
  overviewStudent: id => http.get(`/admin/overview/student/${id}`),
  overviewTeacher: id => http.get(`/admin/overview/teacher/${id}`),
  setRole: (id, d) => http.put(`/admin/users/${id}/role`, d),
  delUser: id => http.delete(`/admin/users/${id}`),
  audit: (id, d) => http.post(`/admin/resources/${id}/audit`, d),
  getConfig: () => http.get('/admin/config'),
  saveConfig: d => http.put('/admin/config', d),
  templates: () => http.get('/admin/templates'),
  uploadTemplate: form => http.post('/admin/templates', form)
}

export default http

/* AI 助手（身份由登录态决定，前端不传 role） */
export const assistantApi = {
  chat: d => http.post('/assistant/chat', d)
}

/* 多智能体 Agent */
export const askApi = {
  create: d => http.post('/asks', d),
  list: params => http.get('/asks', { params }),
  accept: id => http.post(`/asks/${id}/accept`),
  reject: (id, d) => http.post(`/asks/${id}/reject`, d),
  del: id => http.delete(`/asks/${id}`)
}

export const courseApi = {
  list: () => http.get('/courses'),
  create: d => http.post('/courses/create', d),
  update: (id, d) => http.put(`/courses/${id}`, d),
  fillPpts: id => http.post(`/courses/${id}/fill-ppts`)
}

export const lunaApi = {
  graph: (subject, mode) => http.get('/luna/graph', { params: { subject, mode } }),
  mastery: (subject, cls) => http.get('/luna/graph/mastery', { params: { subject, class: cls || '' } }),
  node: id => http.get(`/luna/graph/node/${id}`),
  updateNode: (id, d) => http.put(`/luna/graph/node/${id}`, d),
  build: subject => http.post('/luna/graph/build', { subject }),
  reviseEdge: d => http.put('/luna/graph/edge', d),
  syncGraph: d => http.post('/luna/graph/sync', d),
  versions: subject => http.get('/luna/graph/versions', { params: { subject } }),
  path: subject => http.get('/luna/path', { params: { subject } })
}

export const verityApi = {
  review: d => http.post('/verity/review', d),
  queue: () => http.get('/verity/queue'),
  verdict: d => http.post('/verity/verdict', d),
  status: params => http.get('/verity/status', { params })
}

export const sageApi = {
  variants: d => http.post('/sage/variants', d),
  feedback: d => http.post('/sage/feedback', d),
  plan: subject => http.get('/sage/plan', { params: { subject } }),
  mastery: () => http.get('/sage/mastery')
}

export const junoApi = {
  report: cls => http.get('/juno/report', { params: { class: cls } }),
  microEstimate: tagIds => http.post('/juno/micro/estimate', { tag_ids: tagIds }),
  microBatch: tagIds => http.post('/juno/micro/batch', { tag_ids: tagIds }),
  microOne: tagId => http.post('/juno/micro/one', { tag_id: tagId }),
  microProgress: () => http.get('/juno/micro/progress')
}
