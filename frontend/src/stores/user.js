// src/stores/user.js
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { userLoginService } from '@/api/user' // 引入登录接口

// 用户模块
export const useUserStore = defineStore(
  'big-user',
  () => {
    // token
    const token = ref('')
    const setToken = (newToken) => {
      token.value = newToken
      try {
        // 兜底写 localStorage，便于非 Pinia 代码读取
        if (newToken) {
          localStorage.setItem('token', newToken)
        } else {
          localStorage.removeItem('token')
        }
      } catch (e) {
        // ignore
        console.warn('setToken localStorage failed', e)
      }
    }
    const removeToken = () => {
      token.value = ''
      try {
        localStorage.removeItem('token')
      } catch (e) {}
    }

    // 登录方法
    const login = async ({ username, password }) => {
      try {
        const res = await userLoginService({ username, password })
        // 假设后端返回 { data: { access_token: '...' } }
        const accessToken = res?.data?.access_token || ''
        setToken(accessToken)

        // 如果后端同时返回用户信息（例如 res.data.user），可以在这里持久化：
        // if (res.data.user) { localStorage.setItem('user', JSON.stringify(res.data.user)) }

        console.log('登录成功，token 已设置')
        return res
      } catch (err) {
        console.error('登录失败:', err)
        throw err
      }
    }

    // 退出方法
    const logout = () => {
      removeToken()
      // 清理本地存储的用户资料（若存在）
      try {
        localStorage.removeItem('user')
      } catch (e) {}
    }

    return {
      token,
      setToken,
      removeToken,
      login,
      logout,
    }
  },
  {
    persist: true,
  },
)

