import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import request from '@/utils/request.js'

/**
 * Weekly store
 * - 默认使用本地 mock 数据，方便前端开发/调试
 * - 当后端接口可用时，可把注释中 `API` 部分开启，替换为真实请求
 * - 增删改方法会尽量先调用后端，若失败则回退到本地更改（fallback），这样前端联调更顺畅
 */

/* ===========================
   默认本地数据（mock），便于本地开发
   可以根据需要调整这些 mock 条目
   =========================== */
const DEFAULT_TASKS = [
  { id: 't1', title: '撰写日报', color: '#7c3aed' },
  { id: 't2', title: '客户回访', color: '#0ea5e9' },
  { id: 't3', title: '产品复盘', color: '#f97316' },
  { id: 't4', title: '学习时间', color: '#10b981' }
]

// helper: 生成时间槽
function addMinutes(timeStr, mins) {
  const [h, m] = timeStr.split(':').map(Number)
  const d = new Date()
  d.setHours(h); d.setMinutes(m + mins)
  return `${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`
}
function buildTimeSlots() {
  const slots = []
  const morningStarts = ['08:00','08:30','09:00','09:30','10:00','10:30']
  morningStarts.forEach(s => slots.push(`${s} - ${addMinutes(s,30)}`))
  const afternoonStarts = ['13:00','13:30','14:00','14:30','15:00','15:30','16:00','16:30']
  afternoonStarts.forEach(s => slots.push(`${s} - ${addMinutes(s,30)}`))
  const nightStarts = ['18:30','19:00','19:30','20:00','20:30']
  nightStarts.forEach(s => slots.push(`${s} - ${addMinutes(s,30)}`))
  return slots
}

const DEFAULT_SCHEDULE = (() => {
  const slots = buildTimeSlots().length
  const cols = []
  for (let d = 0; d < 7; d++) {
    cols[d] = new Array(slots).fill(null)
  }
  // 示例预填（用于展示合并/进度效果）
  cols[0][0] = 't1'; cols[0][1] = 't1'; cols[0][2] = 't1'
  cols[0][16] = 't2'; cols[0][17] = 't2'
  cols[2][6] = 't3'; cols[2][7] = 't3'; cols[2][8] = 't3'
  cols[5][14] = 't4'; cols[5][15] = 't4'; cols[5][16] = 't4'
  cols[4][2] = 't2'; cols[4][3] = 't2'
  return cols
})()

const DEFAULT_COMPLETED = (() => {
  const slots = buildTimeSlots().length
  const cols = []
  for (let d = 0; d < 7; d++) {
    cols[d] = new Array(slots).fill(false)
  }
  // 示例：若某些格已经完成
  cols[0][0] = true; cols[0][1] = true; cols[5][14] = true
  return cols
})()

const DEFAULT_NOTIFICATIONS = [
  { id: 'n1', title: '任务 t1 被推迟', content: '撰写日报从周二推到周三晚上，因会议占用上午时间', time: new Date().toISOString(), unread: true, pinned: false },
  { id: 'n2', title: '紧急：客户回访提前', content: '客户要求明早9点沟通，原计划周三', time: new Date().toISOString(), unread: true, pinned: false }
]

export const useWeeklyStore = defineStore('weekly', () => {
  // state
  const timeSlots = ref(buildTimeSlots())
  const tasks = ref(DEFAULT_TASKS.slice())
  const schedule = ref(JSON.parse(JSON.stringify(DEFAULT_SCHEDULE)))
  const completed = ref(JSON.parse(JSON.stringify(DEFAULT_COMPLETED)))
  const notifications = ref(DEFAULT_NOTIFICATIONS.slice())
  const priority = ref(tasks.value.map(t => t.id))

  // 计算每个任务的统计（已分配槽、已完成槽、进度%）
  const taskStats = computed(() => {
    const stat = {}
    for (const t of tasks.value) stat[t.id] = { assigned: 0, done: 0, percent: 0 }
    const N = timeSlots.value.length
    for (let d = 0; d < 7; d++) {
      for (let i = 0; i < N; i++) {
        const tid = schedule.value[d][i]
        if (tid) {
          stat[tid].assigned += 1
          if (completed.value[d][i]) stat[tid].done += 1
        }
      }
    }
    for (const k in stat) {
      const s = stat[k]
      s.percent = s.assigned > 0 ? Math.round((s.done / s.assigned) * 10000) / 100 : 0
    }
    return stat
  })

  /* ===========================
     标准外部方法：fetch / add / edit / delete
     这些方法都设计为 "try backend -> fallback to local" 的模式
     =========================== */

  // fetchRecords()：从后端获取数据
  const fetchRecords = async () => {
    try {
      const res = await request.get('/weekly/state')
      const data = res.data
      // 假设后端响应结构 { timeSlots: [], tasks: [], schedule: [...], completed: [...], notifications: [], priority: [] }
      timeSlots.value = data.timeSlots || timeSlots.value
      tasks.value = data.tasks || tasks.value
      schedule.value = data.schedule || schedule.value
      completed.value = data.completed || completed.value
      notifications.value = data.notifications || notifications.value
      priority.value = data.priority || priority.value
      console.log('从后端获取周表数据成功:', data)
      return true
    } catch (err) {
      console.error('获取周表数据失败:', err)
      // 失败时使用空数据，不再使用本地 mock
      timeSlots.value = buildTimeSlots()
      tasks.value = []
      schedule.value = []
      for (let d = 0; d < 7; d++) {
        schedule.value[d] = new Array(timeSlots.value.length).fill(null)
      }
      completed.value = []
      for (let d = 0; d < 7; d++) {
        completed.value[d] = new Array(timeSlots.value.length).fill(false)
      }
      notifications.value = []
      priority.value = []
      return false
    }
  }

  // addRecord (示例：新增一条通知或新增任务) - 返回 true 表示成功
  const addNotification = async (payload) => {
    try {
      const res = await request.post('/weekly/notifications', payload)
      const data = res.data
      if (data.success) {
        notifications.value.unshift(data.notification)
        return true
      }
      throw new Error('Failed to add notification')
    } catch (err) {
      console.warn('addNotification backend error, fallback to local', err)
      const n = { id: 'n_' + Date.now(), title: payload.title, content: payload.content, time: payload.time || new Date().toISOString(), unread: payload.unread ?? true, pinned: false }
      notifications.value.unshift(n)
      return true
    }
  }

  // setTaskAt(dayIndex, slotIndex, taskId) - 设置某个时段对应的任务
  const setTaskAt = async (dayIndex, slotIndex, taskId) => {
    // 添加console.log用于调试
    console.log('setTaskAt - 接收到的参数:', { dayIndex, slotIndex, taskId, taskIdType: typeof taskId })
    
    try {
      const res = await request.post('/weekly/slot', { day: dayIndex, slot: slotIndex, taskId })
      const data = res.data
      if (data.success) {
        // 使用Vue的响应式API更新数组元素
        if (schedule.value[dayIndex]) {
          // 创建新数组以触发响应式更新
          const newDaySchedule = [...schedule.value[dayIndex]]
          // 使用后端返回的task_id（如果存在），否则使用传入的taskId
          newDaySchedule[slotIndex] = data.task_id || taskId
          schedule.value[dayIndex] = newDaySchedule
        }
        // 返回后端的完整响应数据，包括task_id
        return { success: true, task_id: data.task_id || taskId }
      }
      throw new Error('Failed to set task')
    } catch (err) {
      console.warn('setTaskAt backend failed, fallback to local', err)
      // 使用Vue的响应式API更新数组元素
      if (schedule.value[dayIndex]) {
        const newDaySchedule = [...schedule.value[dayIndex]]
        newDaySchedule[slotIndex] = taskId
        schedule.value[dayIndex] = newDaySchedule
      }
      return { success: true, task_id: taskId }
    }
  }

  // toggleComplete(dayIndex, slotIndex) - 切换完成状态
  const toggleComplete = async (dayIndex, slotIndex) => {
    try {
      const res = await request.post('/weekly/slot/complete', { day: dayIndex, slot: slotIndex })
      const data = res.data
      if (data.success) {
        completed.value[dayIndex][slotIndex] = data.completed
        return true
      }
      throw new Error('Failed to toggle complete')
    } catch (err) {
      console.warn('toggleComplete backend failed, fallback to local', err)
      completed.value[dayIndex][slotIndex] = !completed.value[dayIndex][slotIndex]
      return true
    }
  }

  // moveTaskPriority(taskId, direction) - 上移/下移优先级
  const moveTaskPriority = (taskId, direction) => {
    const idx = priority.value.indexOf(taskId)
    if (idx === -1) return false
    const swap = direction === 'up' ? idx - 1 : idx + 1
    if (swap < 0 || swap >= priority.value.length) return false
    const tmp = priority.value[swap]
    priority.value[swap] = priority.value[idx]
    priority.value[idx] = tmp
    // TODO: 可在此处调用后端保存优先级顺序
    return true
  }

  // 删除通知
  const deleteNotification = async (id) => {
    try {
      const res = await request.delete(`/weekly/notifications/${id}`)
      const data = res.data
      if (data.success) {
        notifications.value = notifications.value.filter(n => n.id !== id)
        return true
      }
      throw new Error('Failed to delete notification')
    } catch (err) {
      console.warn('deleteNotification backend failed, fallback to local', err)
      notifications.value = notifications.value.filter(n => n.id !== id)
      return true
    }
  }

  // 编辑通知（示例）
  const editNotification = async (id, payload) => {
    try {
      const res = await request.put(`/weekly/notifications/${id}`, payload)
      const data = res.data
      if (data.success) {
        const idx = notifications.value.findIndex(n => n.id === id)
        if (idx !== -1) {
          notifications.value[idx] = data.notification
          return true
        }
      }
      throw new Error('Failed to edit notification')
    } catch (err) {
      console.warn('editNotification backend failed, fallback to local', err)
      const idx = notifications.value.findIndex(n => n.id === id)
      if (idx !== -1) {
        notifications.value[idx] = { ...notifications.value[idx], ...payload }
        return true
      }
      return false
    }
  }

  // 标记通知已读
  const markNotificationRead = async (id, read = true) => {
    try {
      const res = await request.post(`/weekly/notifications/${id}/read`, { read })
      const data = res.data
      if (data.success) {
        const idx = notifications.value.findIndex(n => n.id === id)
        if (idx !== -1) notifications.value[idx].unread = !read ? true : false
      }
    } catch (err) {
      console.warn('markNotificationRead backend failed, fallback to local', err)
      const idx = notifications.value.findIndex(n => n.id === id)
      if (idx !== -1) notifications.value[idx].unread = !read ? true : false
    }
  }

  const togglePinNotification = async (id) => {
    try {
      const res = await request.post(`/weekly/notifications/${id}/pin`)
      const data = res.data
      if (data.success) {
        const idx = notifications.value.findIndex(n => n.id === id)
        if (idx !== -1) notifications.value[idx].pinned = data.pinned
      }
    } catch (err) {
      console.warn('togglePinNotification backend failed, fallback to local', err)
      const idx = notifications.value.findIndex(n => n.id === id)
      if (idx !== -1) notifications.value[idx].pinned = !notifications.value[idx].pinned
    }
  }

  /* ===========================
     导出 store 方法
     =========================== */
  return {
    timeSlots, tasks, schedule, completed, notifications, priority, taskStats,
    fetchRecords, addNotification, setTaskAt, toggleComplete, moveTaskPriority,
    deleteNotification, editNotification, markNotificationRead, togglePinNotification
  }
})
