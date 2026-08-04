<template>
    <div class="weekly-schedule">
      <table class="schedule-table">
        <thead>
          <tr>
            <!-- 时间段列 -->
            <th class="time-col">时间段</th>
  
            <!-- 周一 ~ 周日：同时显示对应的日期（例如 10月26日） -->
            <th
              v-for="(day, idx) in days"
              :key="`head-${idx}`"
              class="day-head"
            >
              <div class="head-day">{{ day }}</div>
              <div class="head-date">{{ weekDates[idx] }}</div>
            </th>
          </tr>
        </thead>
  
        <tbody>
          <!-- 每一行对应一个时间槽 -->
          <tr
            v-for="(slotLabel, slotIndex) in timeSlots"
            :key="'row-' + slotIndex"
            :class="{ 'separator-row': separatorRows.includes(slotIndex) }"
          >
            <!-- 时间段列 -->
            <td class="time-col">{{ slotLabel }}</td>
  
            <!-- 周一到周日 7 列 -->
            <td
              v-for="d in 7"
              :key="`c-${d}-${slotIndex}`"
              :class="['task-cell', { 'today-col': isTodayColumn(d-1) }]"
            >
              <!-- 编辑态（输入框） -->
              <div v-if="isEditing(d-1, slotIndex)" class="cell-editor">
                <el-input
                  v-model="editing.val"
                  size="small"
                  placeholder="输入任务名，回车"
                  @keyup.enter.native="saveEdit"
                  @blur="saveEdit"
                  ref="editInput"
                />
                <div class="editor-hint">输入后会自动与现有任务匹配或新建</div>
              </div>
  
              <!-- 显示态（白底黑字，文字居中） -->
              <div
                v-else
                class="cell-display"
                :class="cellRoundedClass(d-1, slotIndex)"
                :style="cellStyle(d-1, slotIndex)"
                @dblclick="startEdit(d-1, slotIndex)"
                title="双击编辑该时段（可新增/修改/删除）"
              >
                <span class="cell-text">{{ getCellText(d-1, slotIndex) || '' }}</span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </template>
  
  <script setup>

  //   组件对 store 的修改做了兼容处理，便于在后端接口未就绪时本地调试。
  
  import { ref, computed, watch, nextTick } from 'vue'
  import { useWeeklyStore } from '@/stores/weekly'
  import { ElMessage } from 'element-plus'
  
  const store = useWeeklyStore()
  
  // 周标题（固定周一..周日）
  const days = ['周一','周二','周三','周四','周五','周六','周日']
  
  // 从 store 中读取数据（若未准备好则回退到空数组，避免渲染报错）
  const timeSlots = computed(() => store.timeSlots || [])
  const tasks = computed(() => store.tasks || [])
  const schedule = computed(() => store.schedule || [])
  const completed = computed(() => store.completed || [])
  
  // 编辑态：记录当前正在编辑的单元格 (dayIndex, slotIndex)
  const editingCell = ref({ day: -1, slot: -1 })
  const editing = ref({ val: '' })  // 改为对象ref，包含val属性
  const editInput = ref(null)
  
  // 上午/下午/晚上分隔（视觉间隔）。
  const separatorRows = computed(() => {
    const morningCount = 6
    const afternoonCount = 8
    return [morningCount, morningCount + afternoonCount]
  })
  
  /* ---------------- 计算本周日期（与 Calendar.vue 方法一致，周一为一周起点） ---------------- */
  // 返回形如 ['10月20日','10月21日',...]
  const weekDates = computed(() => {
    const today = new Date()
    const jsDay = today.getDay() // 0 周日, 1 周一, ...
    // 计算到周一的偏移：周一为0，周日 -> 6
    const offsetToMonday = (jsDay + 6) % 7
    const monday = new Date(today)
    monday.setHours(0,0,0,0)
    monday.setDate(today.getDate() - offsetToMonday)
  
    const fmt = (d) => `${d.getMonth() + 1}月${d.getDate()}日`
    const arr = []
    for (let i = 0; i < 7; i++) {
      const dt = new Date(monday)
      dt.setDate(monday.getDate() + i)
      arr.push(fmt(dt))
    }
    return arr
  })
  
  // 计算今天在周内的列索引（0-6，0为周一）
  const todayColumnIndex = computed(() => {
    const today = new Date()
    const jsDay = today.getDay()
    return (jsDay + 6) % 7
  })
  
  // 判断某列是否是今天所在列（dayIndex 传 0..6）
  const isTodayColumn = (dayIndex) => dayIndex === todayColumnIndex.value
  
  /* ---------------- 单元格读取/写入工具 ---------------- */
  
  // 安全读取某个格子的 taskId（若数据结构不对返回 null）
  const getCellTaskId = (dayIndex, slotIndex) => {
    if (!Array.isArray(schedule.value)) return null
    const col = schedule.value[dayIndex]
    if (!Array.isArray(col)) return null
    return col[slotIndex] ?? null
  }
  
  // 根据 taskId 查任务 title（若找不到返回空）
  const getCellText = (dayIndex, slotIndex) => {
    const tid = getCellTaskId(dayIndex, slotIndex)
    if (!tid) return ''
    const t = store.tasks?.find?.(x => x.id === tid)
    return t ? t.title : ''
  }
  
  /**
   * 设置某格任务为 title（空字符串则删除）
   * 优先使用 store.setTaskAt(day, slot, taskId)（若存在）
   * 否则尝试直接修改 store.schedule（如果可写）并确保 store.tasks 中存在该任务
   */
  const setCellText = async (dayIndex, slotIndex, title) => {
    title = (title || '').trim()
    if (!title) {
      // 清空该格：尝试调用 store.setTaskAt；否则直接修改 schedule（兼容性处理）
      if (typeof store.setTaskAt === 'function') {
        await store.setTaskAt(dayIndex, slotIndex, null)
        return
      }
      // 直接修改 schedule（非最佳实践，仅用于后端/接口未就绪的本地调试）
      if (Array.isArray(store.schedule) && Array.isArray(store.schedule[dayIndex])) {
        store.schedule[dayIndex].splice(slotIndex, 1, null)
      }
      return
    }

    // 先从已有 tasks 寻找匹配
    let t = Array.isArray(store.tasks) ? store.tasks.find(x => x.title === title) : null
    
    // 确定要发送给后端的taskId
    let taskIdToSend = null
    if (t) {
      // 如果任务已存在，使用其ID
      taskIdToSend = t.id
    } else {
      // 如果任务不存在，直接发送标题字符串，让后端创建新任务
      taskIdToSend = title
    }
    
    // 添加console.log用于调试
    console.log('setCellText - 发送给后端的taskId:', taskIdToSend, '类型:', typeof taskIdToSend)
    
    if (typeof store.setTaskAt === 'function') {
      await store.setTaskAt(dayIndex, slotIndex, taskIdToSend)
    } else {
      // 回退写入 schedule
      if (Array.isArray(store.schedule) && Array.isArray(store.schedule[dayIndex])) {
        store.schedule[dayIndex].splice(slotIndex, 1, taskIdToSend)
      }
    }
  }
  
  /* ---------------- 编辑交互 ---------------- */
  const isEditing = (dayIndex, slotIndex) => {
    return editingCell.value.day === dayIndex && editingCell.value.slot === slotIndex
  }
  
  const startEdit = (dayIndex, slotIndex) => {
    editingCell.value = { day: dayIndex, slot: slotIndex }
    const currentText = getCellText(dayIndex, slotIndex) || ''
    editing.value = { val: currentText }  // 使用对象形式，包含val属性
    nextTick(() => {
      if (editInput.value && editInput.value.focus) {
        try { editInput.value.focus() } catch (e) { /* 容错 */ }
      }
    })
  }
  
  const saveEdit = async () => {
    const { day, slot } = editingCell.value
    if (day < 0 || slot < 0) {
      editingCell.value = { day: -1, slot: -1 }
      editing.value = { val: '' }
      return
    }
    const val = (editing.value.val || '').trim()  // 从editing.value.val中获取值
    // 添加console.log用于调试
    console.log('saveEdit - 用户输入的值:', val, '类型:', typeof val)
    
    try {
      await setCellText(day, slot, val)
      // 强制重新拉取最新的任务列表和排班表，确保Vue能识别新ID并正确渲染
      await store.fetchRecords()
      editingCell.value = { day: -1, slot: -1 }
      editing.value = { val: '' }
      ElMessage.success('保存成功')
    } catch (err) {
      console.error(err)
      ElMessage.error('保存失败')
    }
  }
  
  /* ---------------- 连续视觉圆角（保留但不改变背景色） */
  // 判断上方是否同名
  const sameAbove = (dayIndex, slotIndex) => {
    if (slotIndex <= 0) return false
    return getCellText(dayIndex, slotIndex) && getCellText(dayIndex, slotIndex) === getCellText(dayIndex, slotIndex - 1)
  }
  // 判断下方是否同名
  const sameBelow = (dayIndex, slotIndex) => {
    if (slotIndex >= (timeSlots.value.length - 1)) return false
    return getCellText(dayIndex, slotIndex) && getCellText(dayIndex, slotIndex) === getCellText(dayIndex, slotIndex + 1)
  }
  const cellRoundedClass = (dayIndex, slotIndex) => {
    const top = sameAbove(dayIndex, slotIndex)
    const bottom = sameBelow(dayIndex, slotIndex)
    return {
      'rounded-top': !top && bottom,
      'rounded-bottom': top && !bottom,
      'rounded-mid': top && bottom,
      'rounded-single': !top && !bottom
    }
  }
  
  /* ---------------- 单元格样式（白底黑字；空白格虚线边框） ---------------- */
  const cellStyle = (dayIndex, slotIndex) => {
    const tid = getCellTaskId(dayIndex, slotIndex)
    if (!tid) {
      return {
        background: '#ffffff',
        border: '1px dashed #e6e6e6',
        color: '#111'
      }
    }
    return {
      background: '#ffffff',
      color: '#111',
      border: '1px solid rgba(0,0,0,0.03)'
    }
  }
  
  // 监听 schedule/tasks 变化以便在编辑后 UI 刷新（深度监听）
  watch(() => [schedule.value, tasks.value], () => {}, { deep: true })
  </script>
  
  <style scoped>
  /* 表格整体 */
  .schedule-table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
    background: transparent;
  }
  
  /* 表头：浅紫背景 */
  .schedule-table thead th {
    background: linear-gradient(90deg,#f6f0ff,#faf8ff);
    color: #4c2fbf;
    font-weight: 700;
    padding: 10px;
    border: 1px solid #efe8ff;
    text-align: center;
  }
  .day-head { padding: 6px 4px; }
  .head-day { font-size: 14px; font-weight:700 }
  .head-date { font-size:12px; color:#6b5fb6; margin-top:4px }
  
  /* 时间段列 */
  .time-col {
    width: 128px;
    background: #fbf6ff;
    font-weight: 600;
    color: #3b2a80;
    border-right: 1px solid #efe8ff;
    text-align: center;
  }
  
  /* 单元格基础：居中 */
  .task-cell { padding: 6px; height: 48px; }
  
  /* 显示态：白底黑字，文字居中（水平垂直均居中） */
  .cell-display {
    width: 100%;
    height: 100%;
    border-radius: 8px;
    padding: 6px 8px;
    box-sizing: border-box;
    display:flex;
    align-items:center;
    justify-content:center; /* 水平居中 */
    overflow:hidden;
    cursor: pointer;
    text-align:center;
  }
  .cell-text { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-weight:600; color:#111 }
  
  /* 编辑态 */
  .cell-editor { display:flex; flex-direction:column; gap:6px; }
  .editor-hint { font-size:12px; color:#888 }
  
  /* 圆角处理（连续相同文本的视觉连接） */
  .rounded-single { border-radius:8px; }
  .rounded-top { border-top-left-radius:8px; border-top-right-radius:8px; border-bottom-left-radius:2px; border-bottom-right-radius:2px; }
  .rounded-bottom { border-bottom-left-radius:8px; border-bottom-right-radius:8px; border-top-left-radius:2px; border-top-right-radius:2px; }
  .rounded-mid { border-radius:2px; }
  
  /* 上午/下午/晚上之间的视觉间隔 */
  .separator-row td { border-top: 8px solid transparent; }
  
  /* 今天列高亮：覆盖单元显示态背景为浅紫（编辑态不受此影响） */
  .today-col .cell-display {
    background: linear-gradient(90deg,#f6f0ff,#fbf8ff);
    border: 1px solid rgba(139,92,246,0.12);
  }
  
  /* 响应式小屏 */
  @media (max-width: 900px) {
    .time-col { width: 100px; font-size: 13px; }
    .cell-text { font-size: 13px; }
    .head-date { font-size:11px }
  }
  </style>
  
  
  
  
  
  