import { defineStore } from 'pinia'
import { ref } from 'vue'
import { getInfoByCategoryService } from '@/api/conversation'

export const useLifeStore = defineStore('life', () => {
  const records = ref([])

  // 统一格式化后端数据为前端所需结构
  const normalizeList = (data) => {
    return data.map(item => ({
      id: item.id ?? item._id, // 保留原始 id
      _id: item.id ?? item._id ?? String(Math.random()), // 兼容性：同时保留 _id
      title: item.title ?? item.description ?? '',
      category: item.category ?? '生活',
      content: item.content ?? item.description ?? '',
      timestamp: item.created_at ?? item.timestamp ?? item.time ?? new Date().toISOString().split('T')[0],
      // 新增 due_time 字段
      due_time: item.due_time ?? null
    }))
  }

  // 拉取生活记录（按需覆盖示例数据）
  const fetchRecords = async (merge = false) => {
    try {
      const res = await getInfoByCategoryService('life')
      console.log('生活接口返回数据:', res)
      
      // 处理不同的响应数据结构
      const data = res?.data?.data || res?.data || []
      
      if (Array.isArray(data) && data.length > 0) {
        const normalized = normalizeList(data)
        console.log('标准化后的数据:', normalized)
        
        if (merge) {
          // 合并模式：保留现有记录，只更新匹配的记录
          const existingIds = new Set(records.value.map(r => r.id || r._id))
          normalized.forEach(newRecord => {
            const existingIndex = records.value.findIndex(r => (r.id || r._id) === (newRecord.id || newRecord._id))
            if (existingIndex !== -1) {
              // 更新现有记录
              records.value[existingIndex] = newRecord
            } else {
              // 添加新记录
              records.value.push(newRecord)
            }
          })
        } else {
          // 完全替换模式（默认）
          records.value = normalized
        }
      } else {
        console.warn('生活接口返回空数据或数据格式不正确:', data)
        // 如果返回空数据，不清空现有数据，只是警告
      }
      return records.value
    } catch (error) {
      console.error('获取生活数据失败:', error)
      console.error('错误详情:', error.response?.data || error.message)
      // 返回现有示例数据以保证界面可用
      return records.value
    }
  }

  const addRecord = (record) => {
    records.value.unshift({
      ...record,
      _id: Date.now().toString(),
      category: '生活',
      timestamp: record.timestamp || new Date().toISOString().split('T')[0]
    })
  }

  const editRecord = (id, updatedData) => {
    // 支持通过 _id 或 id 查找
    const index = records.value.findIndex(r => r._id === id || r.id === id)
    if (index !== -1) {
      records.value[index] = {
        ...records.value[index],
        ...updatedData,
        // 确保保留 id 和 _id
        id: records.value[index].id || records.value[index]._id,
        _id: records.value[index]._id || records.value[index].id
      }
    } else {
      console.warn('编辑记录时未找到记录，ID:', id, '现有记录:', records.value.map(r => ({ id: r.id, _id: r._id })))
    }
  }

  const deleteRecord = (id) => {
    records.value = records.value.filter(r => r._id !== id)
  }

  return {
    records,
    fetchRecords,
    addRecord,
    editRecord,
    deleteRecord
  }
}, {
  persist: true
})
