/* 用户状态：token 持久化、角色（教师/学生/管理员权限隔离） */
import { defineStore } from 'pinia'
import { authApi } from '@/api'

export const useUserStore = defineStore('user', {
  state: () => ({
    token: localStorage.getItem('zg_token') || '',
    user: JSON.parse(localStorage.getItem('zg_user') || 'null')
  }),
  getters: {
    role: s => s.user?.role || '',
    isTeacher: s => s.user?.role === 'teacher',
    isStudent: s => s.user?.role === 'student',
    isAdmin: s => s.user?.role === 'admin',
    home: s => ({ teacher: '/teacher', student: '/student', admin: '/admin' }[s.user?.role] || '/login')
  },
  actions: {
    async login(payload) {
      const d = await authApi.login(payload)
      this.setAuth(d)
      return d
    },
    async register(payload) {
      const d = await authApi.register(payload)
      this.setAuth(d)
      return d
    },
    setAuth({ token, user }) {
      this.token = token; this.user = user
      localStorage.setItem('zg_token', token)
      localStorage.setItem('zg_user', JSON.stringify(user))
    },
    logout() {
      this.token = ''; this.user = null
      localStorage.removeItem('zg_token'); localStorage.removeItem('zg_user')
    }
  }
})
