<template>
  <div class="finance-page">
    <div class="records-page">
      <div class="page-header">
        <h1>历史事项记录 -- 财务</h1>
        <button class="back-btn" @click="goHome">
          <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M11.67 3.87L9.9 2.1 0 12l9.9 9.9 1.77-1.77L3.54 12l8.13-8.13z" fill="currentColor"/>
          </svg>
          返回首页
        </button>
      </div>

      <div class="calendar-section">
        <RecordCalendar
          :records="financeRecords"
          :summary="financeStore.summary"
          category="财务"
          @date-click="handleDateClick"
          color-system="blue"
        />
        <div class="monthly-summary" v-if="financeStore.summary?.monthly">
          <span class="income-total">本月收入：+{{ (financeStore.summary.monthly.income || 0).toFixed(2) }}</span>
          <span class="expense-total">本月支出：-{{ (financeStore.summary.monthly.expense || 0).toFixed(2) }}</span>
          <span :class="(financeStore.summary.monthly.net || 0) >= 0 ? 'income-total' : 'expense-total'">
            净额：{{ (financeStore.summary.monthly.net || 0) >= 0 ? '+' : '' }}{{ (financeStore.summary.monthly.net || 0).toFixed(2) }}
          </span>
        </div>
      </div>

      <div class="records-table-container">
        <table class="records-table">
          <thead>
            <tr>
              <th>上传时间</th>
              <th>主题</th>
              <th>详细内容</th>
              <th>金额</th>
              <th>事件时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(record, index) in filteredRecords" :key="record._id ?? index">
              <td>{{ formatDate(record.timestamp) }}</td>
              <td>{{ record.title }}</td>
              <td class="content-cell">
                <div class="content-text">{{ record.content ?? record.description }}</div>
              </td>
              <td :class="(Number(record.amount) || 0) >= 0 ? 'income-amount' : 'expense-amount'">
                <span v-if="Number.isFinite(Number(record.amount))">
                  {{ Number(record.amount) >= 0 ? '+' : '' }}{{ Number(record.amount).toFixed(2) }}
                </span>
                <span v-else>-</span>
              </td>
              <td>{{ formatDueTime(record.due_time) }}</td>
              <td class="actions-cell">
                <button class="edit-btn" @click="openEditDialog(record)">
                  <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04c.39-.39.39-1.02 0-1.41l-2.34-2.34c-.39-.39-1.02-.39-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z" fill="currentColor"/>
                  </svg>
                </button>
                <button class="delete-btn" @click="confirmDelete(record, financeStore)">
                  <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z" fill="currentColor"/>
                  </svg>
                </button>
              </td>
            </tr>

            <tr v-if="filteredRecords.length === 0">
              <td colspan="6" class="empty-state">
                {{ activeDate ? `${activeDate.dateStr} 暂无财务记录` : '暂无财务记录' }}
                <button class="add-first-btn" @click="goHome">
                  添加第一条记录
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 编辑弹窗 -->
      <el-dialog v-model="editDialogVisible" title="编辑财务记录" width="500px">
        <el-form :model="editForm" label-width="100px">
          <el-form-item label="上传时间">
            <el-date-picker
              v-model="editForm.timestamp"
              type="date"
              placeholder="选择日期"
              format="YYYY-MM-DD"
              value-format="YYYY-MM-DD"
            />
          </el-form-item>
          <el-form-item label="主题">
            <el-input v-model="editForm.title" />
          </el-form-item>
          <el-form-item label="金额">
            <el-input
              v-model="editForm.amount"
              type="number"
              placeholder="收入为正，支出为负"
            />
          </el-form-item>
          <el-form-item label="详细内容">
            <el-input type="textarea" v-model="editForm.content" :rows="4" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="editDialogVisible = false">取消</el-button>
          <el-button
            :style="{ backgroundColor: 'rgba(76, 110, 245, 0.1)', color: '#4c6ef5' }"
            @click="submitEdit"
          >
            提交
          </el-button>
        </template>
      </el-dialog>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useFinanceStore } from '@/stores/finance'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import RecordCalendar from '@/components/Calendar/RecordCalendar.vue'
import { deleteInfoItemService, editInfoItemService } from '@/api/conversation'

// 路由
const router = useRouter()
const goHome = () => router.push('/')

// store
const financeStore = useFinanceStore()
const financeRecords = computed(() =>
  (financeStore.records ?? []).map(record => ({
    ...record,
    timestamp: record.timestamp || record.time || record.date,
    category: record.category || '财务',
    amount: typeof record.amount === 'number' ? record.amount : (record.amount ? parseFloat(record.amount) : 0)
  }))
)

// 工具
const formatDate = (timestamp) => {
  if (!timestamp) return '';
  if (typeof timestamp === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(timestamp)) {
    return timestamp;
  }
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) return '';
  return `${date.getFullYear()}-${(date.getMonth() + 1).toString().padStart(2, '0')}-${date.getDate().toString().padStart(2, '0')}`
}

// 格式化事件时间
const formatDueTime = (dueTime) => {
  if (!dueTime) return '-'
  try {
    const date = new Date(dueTime)
    if (Number.isNaN(date.getTime())) return '-'
    return `${date.getFullYear()}-${(date.getMonth() + 1).toString().padStart(2, '0')}-${date.getDate().toString().padStart(2, '0')} ${date.getHours().toString().padStart(2, '0')}:${date.getMinutes().toString().padStart(2, '0')}`
  } catch (e) {
    return '-'
  }
}

// 筛选
const activeDate = ref(null)
const filteredRecords = computed(() => {
  let result = financeRecords.value
  if (activeDate.value) {
    result = result.filter(r => formatDate(r.timestamp) === activeDate.value.dateStr)
  }
  return result
})

// 编辑弹窗
const editDialogVisible = ref(false)
const editForm = ref({ 
  id: '', 
  _id: '', 
  timestamp: '', 
  title: '', 
  content: '',
  amount: 0
})

const openEditDialog = (record) => {
  editForm.value = {
    id: record.id || record._id,
    _id: record._id || record.id,
    timestamp: record.timestamp || record.date,
    title: record.title,
    content: record.content || record.description,
    amount: typeof record.amount === 'number' ? record.amount : (record.amount ? parseFloat(record.amount) : 0)
  }
  editDialogVisible.value = true
}

const submitEdit = async () => {
  if (!editForm.value._id) return
  
  try {
    const infoId = editForm.value.id || editForm.value._id
    if (!infoId) {
      ElMessage.error('无法获取记录ID，编辑失败')
      return
    }
    
    const cleanId = String(infoId).split(':')[0].trim()
    
    console.log('准备编辑信息项，ID:', cleanId, '原始ID:', infoId)
    
    // 调用后端编辑接口
    const payload = {
      title: editForm.value.title,
      description: editForm.value.content,
      category: 'finance'
    }
    
    await editInfoItemService(cleanId, payload)
    
    // 先更新本地 store（乐观更新）
    financeStore.editRecord(editForm.value._id, {
      title: editForm.value.title,
      content: editForm.value.content,
      timestamp: editForm.value.timestamp,
      amount: editForm.value.amount
    })
    
    ElMessage.success('财务记录已更新')
    editDialogVisible.value = false
    
    // 延迟刷新数据，确保后端已更新
    setTimeout(async () => {
      try {
        await financeStore.fetchRecords(true)
      } catch (error) {
        console.error('刷新数据失败:', error)
      }
    }, 1000)
  } catch (error) {
    console.error('编辑失败:', error)
    console.error('错误详情:', error.response?.data || error.message)
    ElMessage.error(`编辑失败: ${error.response?.data?.message || error.message || '请稍后重试'}`)
  }
}

const confirmDelete = async (record, store) => {
  if (!record) return
  const title = record.title || '该记录'

  try {
    await ElMessageBox.confirm(`确定要删除 "${title}" 吗？`, '删除确认', {
      confirmButtonText: '确认',
      cancelButtonText: '取消',
      type: 'warning',
      closeOnClickModal: false
    })

    try {
      const infoId = record.id || record._id
      
      if (!infoId) {
        ElMessage.error('无法获取记录ID，删除失败')
        return
      }
      
      const cleanId = String(infoId).split(':')[0].trim()
      
      console.log('准备删除信息项，ID:', cleanId, '原始ID:', infoId)
      
      await deleteInfoItemService(cleanId)
      ElMessage.success('记录已删除')
      
      await store.fetchRecords()
    } catch (err) {
      console.error('删除失败:', err)
      console.error('错误详情:', err.response?.data || err.message)
      ElMessage.error(`删除失败: ${err.response?.data?.message || err.message || '请稍后重试'}`)
    }

  } catch (e) {
    ElMessage.info('已取消')
  }
}

// 日历点击
const handleDateClick = (date) => {
  activeDate.value = date
}

// 初始化
onMounted(() => {
  const now = new Date()
  financeStore.fetchRecords()
  financeStore.fetchSummary(now.getFullYear(), now.getMonth() + 1)
})
</script>

<style scoped src="@/style/Meeting.css"></style>

<style scoped>
.monthly-summary {
  display: flex;
  gap: 24px;
  justify-content: center;
  padding: 12px 0 4px;
  font-size: 15px;
  font-weight: 500;
}
.income-total { color: #16a34a; }
.expense-total { color: #dc2626; }
</style>