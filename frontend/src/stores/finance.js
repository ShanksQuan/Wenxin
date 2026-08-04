import { defineStore } from 'pinia'
import { ref } from 'vue'
import { getInfoByCategoryService, getFinanceSummaryService } from '@/api/conversation'

export const useFinanceStore = defineStore('finance', () => {
  const records = ref([])
  const summary = ref({ dates: {}, monthly: { income: 0, expense: 0, net: 0 } })
  const pad2 = (n) => String(n).padStart(2, '0')

  const loadRecordsByMonth = (year, month) => {
    const monthStr = pad2(month + 1)
    // 筛选现有 records 中「属于该年月」的记录（date 以 "YYYY-MM" 开头）
    const filteredRecords = records.value.filter(record => 
      record.date && record.date.startsWith(`${year}-${monthStr}`)
    )
    // 如果没有对应年月的记录，初始化模拟数据
    if (filteredRecords.length === 0) {
      console.log('初始化模拟数据')
    }
  }

  //规格化后端得到数据
  const normalizeList = (data) => {
    return data.map(item => {
      // 处理时间戳
      let timestamp = item.created_at || item.timestamp
      if (timestamp) {
        // 如果是字符串，转换为时间戳
        if (typeof timestamp === 'string') {
          timestamp = new Date(timestamp).getTime()
        }
      } else {
        timestamp = new Date().getTime()
      }
      
      // 处理日期（优先用 due_time 作为交易日期，fallback 到上传时间）
      const dateObj = new Date(timestamp)
      let date
      if (item.due_time) {
        const d = new Date(item.due_time)
        date = `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
      } else {
        date = item.date || `${dateObj.getFullYear()}-${pad2(dateObj.getMonth() + 1)}-${pad2(dateObj.getDate())}`
      }
      
      // 处理金额和类型
      let amount = item.amount ?? item.metadata_info?.amount ?? 0
      let type = item.type || item.category || (amount >= 0 ? 'income' : 'expense')
      
      // 如果没有明确的类型，根据分类来判断
      if (!item.type) {
        if (item.category === 'finance') {
          type = amount >= 0 ? 'income' : 'expense'
        } else {
          type = amount >= 0 ? 'income' : 'expense'
        }
      } else {
        type = item.type
      }
      
      return {
        id: item.id ?? item._id ?? String(Math.random()),
        _id: item.id ?? item._id ?? String(Math.random()),
        title: item.title ?? item.description ?? '',
        category: item.category ?? '财务',
        content: item.content ?? item.description ?? '',
        description: item.description ?? item.content ?? '',
        timestamp: timestamp,
        date: date,
        type: type,
        amount: Math.abs(amount) * (type === 'income' ? 1 : -1),
        due_time: item.due_time ?? null
      }
    })
  }

  const fetchRecords = async () => {
    try {
      const res = await getInfoByCategoryService('finance')
      console.log('财务接口返回数据:', res)
      
      // 处理不同的响应数据结构
      const data = res?.data?.data || res?.data || []
      
      if (Array.isArray(data) && data.length > 0) {
        const normalized = normalizeList(data)
        console.log('标准化后的数据:', normalized)
        records.value = normalized
      } else {
        console.warn('财务接口返回空数据或数据格式不正确:', data)
      }
      return records.value
    } catch (error) {
      console.error('获取财务数据失败:', error)
      console.error('错误详情:', error.response?.data || error.message)
      // 失败时使用模拟数据
    }
  }


  const fetchSummary = async (year, month) => {
    try {
      const res = await getFinanceSummaryService(year, month)
      summary.value = res?.data || { dates: {}, monthly: { income: 0, expense: 0, net: 0 } }
    } catch (e) {
      console.error('获取财务摘要失败:', e)
    }
  }

  const addRecord = (record) => {
    records.value.unshift({
      ...record,
      id: Date.now().toString(),
      _id: Date.now().toString(), // 兼容原有ID字段
      timestamp: new Date().getTime(),
      category: '财务'
    })
  }

  // 编辑函数
  const editRecord = (id, updatedData) => {
    const index = records.value.findIndex(r => r.id === id || r._id === id)
    if (index !== -1) {
      records.value[index] = {
        ...records.value[index],
        ...updatedData
      }
    }
  }

  const deleteRecord = (id) => {
    records.value = records.value.filter(r => r.id !== id && r._id !== id)
  }

  return {
    records,
    summary,
    fetchRecords,
    fetchSummary,
    addRecord,
    editRecord,
    deleteRecord,
    loadRecordsByMonth
  }
}, {
  persist: true
})
