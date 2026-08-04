import { useUserStore } from '@/stores/user'
import axios from 'axios'
import router from '@/router'
import { ElMessage } from 'element-plus'

const baseURL = '/api'

const instance = axios.create({
  baseURL,
  timeout: 30000,
})

instance.interceptors.request.use(
  (config) => {
    const userStore = useUserStore()

    if (userStore.token) {
      config.headers.Authorization = `Bearer ${userStore.token}`
    }

    if (!config.headers['Content-Type'] && !(config.data instanceof FormData)) {
      config.headers['Content-Type'] = 'application/json'
    }

    return config
  },
  (err) => Promise.reject(err),
)

instance.interceptors.response.use(
  (res) => {
    if (res.data?.code === 0 || !('code' in res.data)) {
      return res
    }

    ElMessage({
      message: res.data.message || '服务异常',
      type: 'error',
    })

    return Promise.reject(res.data)
  },
  (err) => {
    ElMessage({
      message: err.response?.data?.message || '服务异常',
      type: 'error',
    })

    if (err.response?.status === 401) {
      router.push('/login')
    }

    return Promise.reject(err)
  },
)

export default instance
export { baseURL }

