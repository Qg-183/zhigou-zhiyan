<template>
  <!-- 登录页：现代 AI 产品风 —— 左侧品牌/能力，右侧角色分流登录卡片 -->
  <div class="page">
    <!-- 背景装饰 -->
    <div class="bg">
      <span class="blob b1"></span>
      <span class="blob b2"></span>
      <span class="grid"></span>
    </div>

    <!-- 左：品牌与能力（图标化，非长文）-->
    <section class="brand">
      <div class="logo">
        <BrandMark :size="54" class="mark" />
        <span class="word">智构<em>知演</em></span>
      </div>
      <p class="tag">把一堂课，变成会说话的知识网络</p>

      <div class="caps">
        <div class="cap"><i class="ci"><ZgIcon name="video" size="24" /></i><div><b>视频结构化</b><span>授课视频 → 知识框架</span></div></div>
        <div class="cap"><i class="ci"><ZgIcon name="teacher" size="24" /></i><div><b>AI 备课</b><span>知识点 → PPT → 讲解视频</span></div></div>
        <div class="cap"><i class="ci"><ZgIcon name="write" size="24" /></i><div><b>手写识别</b><span>拍照 OCR + 语义规整</span></div></div>
        <div class="cap"><i class="ci"><ZgIcon name="target" size="24" /></i><div><b>薄弱闭环</b><span>答题诊断 → 费曼输出</span></div></div>
      </div>
      <!-- 系统吉祥物「知麟」：当前选中的角色在这里招手欢迎（只新增这一块，原有版式不动） -->
      <div class="mascot-stage">
        <canvas ref="stageRef" aria-label="系统吉祥物知麟"></canvas>
      </div>
    </section>

    <!-- 右：登录/注册卡片 -->
    <section class="panel">
      <div class="card">
        <div class="tabs">
          <button :class="{ on: tab === 'login' }" @click="tab = 'login'">登录</button>
          <button :class="{ on: tab === 'register' }" @click="tab = 'register'">注册</button>
        </div>

        <!-- 角色入口：一键填充演示账号，突出教师端/学生端 -->
        <div v-if="tab === 'login'" class="roles">
          <button v-for="r in ROLE_KEYS" :key="r" class="role"
                  :data-role="r" :class="{ on: rolePick === r }" @click="pickRole(r)">
            <span class="ric"><el-icon><component :is="ROLE_ICON[r]" /></el-icon></span>
            <span class="rname">{{ ROLE_LABEL[r] }}</span>
          </button>
        </div>

        <el-form :model="f" label-position="top" @keyup.enter="submit">
          <el-form-item label="用户名">
            <el-input v-model="f.username" size="large" placeholder="请输入用户名" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="f.password" size="large" type="password" show-password placeholder="请输入密码" />
          </el-form-item>

          <template v-if="tab === 'register'">
            <el-form-item label="身份">
              <div class="reg-roles">
                <button type="button" v-for="r in ['teacher', 'student']" :key="r"
                        class="role wide" :data-role="r" :class="{ on: f.role === r }"
                        @click="f.role = r">
                  <span class="ric"><el-icon><component :is="ROLE_ICON[r]" /></el-icon></span>
                  {{ ROLE_LABEL[r] }}
                </button>
              </div>
            </el-form-item>
            <el-form-item label="姓名">
              <el-input v-model="f.display_name" size="large" placeholder="你的称呼" />
            </el-form-item>
            <el-form-item v-if="f.role === 'student'" label="班级">
              <el-input v-model="f.class_name" size="large" placeholder="如：计算机2301" />
            </el-form-item>
          </template>

          <el-button type="primary" size="large" class="submit" :loading="busy" @click="submit">
            {{ tab === 'login' ? '进入平台' : '注册并进入' }}
          </el-button>
        </el-form>

        <p class="tip">演示账号已按上方角色自动填好，直接点击「进入平台」</p>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ElMessage } from 'element-plus'
import BrandMark from '@/components/BrandMark.vue'
import ZgIcon from '@/components/ZgIcon.vue'
import { ensureMascot } from '@/utils/mascotLoader'

const store = useUserStore(); const router = useRouter()
const tab = ref('login'); const busy = ref(false); const rolePick = ref('teacher')

const ROLE_KEYS = ['teacher', 'student', 'admin']
const ROLE_LABEL = { teacher: '教师端', student: '学生端', admin: '管理员端' }
const ROLE_ICON = { teacher: 'EditPen', student: 'Reading', admin: 'Setting' }
const DEMO = {
  teacher: { username: 'teacher01', password: 'teach-demo-2026', role: 'teacher' },
  student: { username: 'student01', password: 'learn-demo-2026', role: 'student' },
  admin:   { username: 'admin', password: 'admin-demo-2026', role: 'admin' }
}

const f = reactive({ ...DEMO.teacher, display_name: '', class_name: '' })
function pickRole(r) {
  rolePick.value = r
  Object.assign(f, DEMO[r])
  if (mascot) { mascot.setRole(r); mascot.play(`welcome_${r}`, { loop: true }) }
}

/* ---------- 登录页吉祥物「知麟」（3D 网格模型 + 招手欢迎动作） ----------
   脚本与素材放在 public/ 下（/mascot.js、/three.min.js、/mascot3d/*），
   只在登录页按需加载；吉祥物只是装饰，加载失败不影响登录。 */
const stageRef = ref(null)
let mascot = null
let narrowMq = null

function syncMascotRun() {
  if (!mascot) return
  if (narrowMq && narrowMq.matches) mascot.stop(); else mascot.start()   // 窄屏左侧整体隐藏时不必空转
}

onMounted(async () => {
  try {
    await ensureMascot(rolePick.value)
    mascot = window.Mascot.create({
      canvas: stageRef.value, role: rolePick.value, view: 'full', zoom: 0.94
    })
    mascot.play(`welcome_${rolePick.value}`, { loop: true })
    narrowMq = window.matchMedia('(max-width: 900px)')
    narrowMq.addEventListener('change', syncMascotRun)
    syncMascotRun()
  } catch (err) {
    console.warn('[登录页吉祥物] 初始化失败：', err)
  }
})

onBeforeUnmount(() => {
  if (narrowMq) { narrowMq.removeEventListener('change', syncMascotRun); narrowMq = null }
  if (mascot) { mascot.dispose(); mascot = null }
})

async function submit() {
  if (!f.username || !f.password) return ElMessage.warning('请填写用户名和密码')
  busy.value = true
  try {
    if (tab.value === 'login') await store.login({ username: f.username, password: f.password })
    else await store.register({ ...f })
    ElMessage.success('欢迎进入智构知演')
    router.push(store.home)
  } finally { busy.value = false }
}
</script>

<style scoped lang="scss">
.page { position: relative; min-height: 100vh; display: flex; align-items: center;
  justify-content: space-between; gap: 40px; padding: 5vh 7vw; overflow: hidden;
  background: #0b1024; }

/* 背景 */
.bg { position: absolute; inset: 0; z-index: 0; }
.bg .grid { position: absolute; inset: 0; opacity: .5;
  background-image: linear-gradient(rgba(255,255,255,.04) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,.04) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(circle at 30% 40%, #000 0%, transparent 75%); }
.blob { position: absolute; border-radius: 50%; filter: blur(90px); opacity: .55; }
.b1 { width: 460px; height: 460px; left: -120px; top: -80px;
  background: radial-gradient(circle, #4f46e5, transparent 70%); }
.b2 { width: 520px; height: 520px; right: -160px; bottom: -160px;
  background: radial-gradient(circle, #0d9488, transparent 70%); }

/* 左：品牌 */
.brand { position: relative; z-index: 1; color: #fff; max-width: 560px; }
.logo { display: flex; align-items: center; gap: 14px; }
.mark { display: block; flex-shrink: 0; filter: drop-shadow(0 8px 22px rgba(79,70,229,.45)); }
.word { font-size: 40px; font-weight: 900; letter-spacing: 3px; }
.word em { font-style: normal; color: #8fb5ff; }
.tag { font-size: 18px; color: #c7d2fe; margin: 18px 0 40px; font-weight: 500; }
.caps { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.mascot-stage { height: 400px; margin-top: 18px; pointer-events: none; }
.mascot-stage canvas { width: 100%; height: 100%; display: block; }
.cap { display: flex; align-items: center; gap: 13px; padding: 15px 17px; border-radius: 15px;
  background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.09); backdrop-filter: blur(6px);
  transition: transform .18s, background .18s; }
.cap:hover { transform: translateY(-2px); background: rgba(255,255,255,.11); }
.cap .ci { font-size: 24px; width: 44px; height: 44px; flex-shrink: 0; border-radius: 12px;
  display: flex; align-items: center; justify-content: center; background: rgba(255,255,255,.1); }
.cap b { display: block; font-size: 15.5px; font-weight: 700; }
.cap span { font-size: 13px; color: #a9b6e0; }

/* 右：卡片 */
.panel { position: relative; z-index: 1; }
.card { width: 420px; background: rgba(255,255,255,.97); border-radius: 22px;
  padding: 30px 34px 26px; box-shadow: 0 30px 70px rgba(0,0,0,.4); }
.tabs { display: flex; gap: 6px; background: #f1f3f9; border-radius: 12px; padding: 5px; margin-bottom: 22px; }
.tabs button { flex: 1; border: none; background: transparent; padding: 10px; border-radius: 9px;
  font-size: 16px; font-weight: 600; color: #64748b; cursor: pointer; transition: .18s; }
.tabs button.on { background: #fff; color: #4f46e5; box-shadow: 0 2px 8px rgba(16,24,40,.1); }

/* 角色入口 */
.roles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 20px; }
.role { border: 1.5px solid var(--zg-border); background: #fff; border-radius: 13px;
  padding: 13px 6px; cursor: pointer; display: flex; flex-direction: column; align-items: center;
  gap: 7px; transition: .18s; }
.role .ric { width: 38px; height: 38px; border-radius: 11px; display: flex; align-items: center;
  justify-content: center; font-size: 20px; color: var(--zg-primary); background: var(--zg-primary-soft); transition: .18s; }
.role .rname { font-size: 13.5px; font-weight: 600; color: #475569; }
.role:hover { border-color: var(--zg-primary-2); }
.role.on { border-color: var(--zg-primary); box-shadow: 0 4px 14px rgba(15,23,42,.1); }
.role.on .ric { background: var(--zg-primary); color: #fff; }
.role.on .rname { color: var(--zg-primary); }
.reg-roles { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; width: 100%; }
.role.wide { flex-direction: row; justify-content: center; gap: 9px; padding: 12px; }
.role.wide .rname, .role.wide { font-size: 15px; font-weight: 600; }

.card :deep(.el-form-item__label) { font-size: 14px; font-weight: 600; color: #3d4c66; padding-bottom: 2px; }
.submit { width: 100%; margin-top: 4px; font-weight: 700; letter-spacing: 2px;
  background: linear-gradient(120deg, #4f46e5, #6366f1); border: none; }
.tip { margin: 15px 0 0; text-align: center; font-size: 13px; color: #94a3b8; }

@media (max-height: 800px) { .mascot-stage { height: 300px; } }
@media (max-width: 900px) { .brand { display: none; } .page { justify-content: center; } }
</style>
