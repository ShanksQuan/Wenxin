<template>
  <div class="home-container">
    <div class="content-grid">
      <!-- 左侧：历史信息对话面板（沿用首页面板与对话样式） -->
      <div class="left-column">
        <section class="panel ask-panel">
          <div class="panel-head" style="display:flex;align-items:center;justify-content:space-between;gap:12px;">
            <h3>{{ conversation?.title || '历史信息' }}</h3>
            <button class="back-btn" @click="goToHome" aria-label="返回首页">
              <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z" fill="currentColor"/>
              </svg>
              返回首页
            </button>
          </div>

          <!-- 加载与错误提示（顶部简要提示，不改变布局） -->
          <div class="loading" v-if="!conversation && isLoading"><p>加载对话详情中...</p></div>
          <div class="error" v-if="error && !isLoading">
            <p>加载失败: {{ error }}</p>
            <button @click="loadConversation()">重试</button>
          </div>

          <!-- 对话历史，使用与首页一致的组件与样式 -->
          <ConversationHistory
            v-if="conversation && !error"
            :conversationHistory="historyList"
            :avatarConfig="avatarConfig"
            :conversationId="conversationId"
          />

          <!-- 追问输入区：复用首页输入样式类 -->
          <div class="input-area" v-if="conversation && !error">
            <textarea
              class="dark-border-input"
              v-model="followUpText"
              placeholder="输入您的追问...（不超过150字，按 Enter 发送，可 Shift+Enter 换行）"
              @keydown.enter.exact.prevent="sendFollowUp"
              :maxlength="MAX_CHARS"
            ></textarea>
            <div class="action-row">
              <button class="submit-btn" @click="sendFollowUp">发送</button>
              <small class="remaining">{{ remainingChars }} 字可输入</small>
            </div>
          </div>
        </section>
      </div>

      <!-- 右侧：功能与今日事件（保持与首页一致） -->
      <div class="right-column">
        <RightPanel />
      </div>
    </div>
  </div>
</template>

<script setup>
import '@/style/Home.css'
import { ref, onMounted, watch, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useHistoryStore } from '@/stores/history.js'
import dayjs from 'dayjs'
import ConversationHistory from '@/components/ConversationHistory.vue'
import RightPanel from '@/components/RightPanel.vue'

const route = useRoute()
const router = useRouter()
const historyStore = useHistoryStore()

const conversation = ref(null)
const followUpText = ref('')
const isLoading = ref(false)
const error = ref(null)
const MAX_CHARS = 150
const conversationId = computed(() => route.params.id)

// Question 页面用于渲染的原始消息集合（保留）
const displayedMessages = computed(() => {
  if (!conversation.value) return []
  if (Array.isArray(conversation.value.messages) && conversation.value.messages.length) {
    return conversation.value.messages
  }
  if (Array.isArray(conversation.value.info_items)) {
    return conversation.value.info_items.map((it, idx) => ({
      id: it.id ?? `info-${idx}`,
      role: it.role ?? 'assistant',
      content: it.content || it.description || it.title || '',
      created_at: it.created_at
    }))
  }
  return []
})

// 转换为 ConversationHistory 所需结构
const historyList = computed(() => {
  return displayedMessages.value.map(m => ({
    id: m.id,
    role: m.role || 'assistant',
    isUser: isUserMessage(m),
    type: isUserMessage(m) ? 'user' : 'consult',
    content: m.content || m.description || m.title || '',
    timestamp: dayjs(m.created_at).format()
  }))
})

// 头像配置（与首页一致）
const avatarConfig = ref({
  user: {
    src: "data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='40' height='40' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='12' r='12' fill='%23e6e9ef'/%3E%3Cg fill='%23111'%3E%3Ccircle cx='12' cy='8' r='3'/%3E%3Cpath d='M4 20c0-3.3 3.6-6 8-6s8 2.7 8 6H4z'/%3E%3C/g%3E%3C/svg%3E",
    alt: '用户头像'
  },
  assistant: { src: '/favicon.png', alt: '问心助手头像' }
})

const remainingChars = computed(() => Math.max(0, MAX_CHARS - (followUpText.value ? followUpText.value.length : 0)))

const formatTime = (timestamp) => timestamp ? dayjs(timestamp).format('YYYY-MM-DD HH:mm') : ''

const isUserMessage = (message) => {
  if (!message) return false
  const role = (message.role || message.sender || '').toString().toLowerCase()
  return role === 'user' || role === 'client' || role === 'me' || role === 'you' ? true : false
}

const isSaveHint = (message) => {
  if (!message) return false
  if (message.save_hint === true) return true
  const text = (message.content || '').toString()
  return /保存|是否需要保存|需要保存/.test(text)
}

function escapeHtml(str) {
  if (str == null) return ''
  return str.toString()
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function formatContent(raw) {
  const s = escapeHtml(raw)
  const withSpaces = s.replace(/ {2,}/g, (m) => {
    const extra = Math.min(m.length - 1, 2)
    return ' ' + '&nbsp;'.repeat(extra)
  })
  return withSpaces.replace(/\n/g, '<br/>')
}

async function loadConversation() {
  if (!conversationId.value) { conversation.value = null; return }
  try {
    isLoading.value = true; error.value = null
    let conv = historyStore.getConversationById(conversationId.value)
    if (!conv || !(conv.messages && conv.messages.length)) {
      try { conv = await historyStore.fetchConversationDetail(conversationId.value) } catch (e) { if (!conv) throw e }
    }
    conversation.value = conv
  } catch (e) {
    console.error('Failed to load conversation:', e)
    error.value = e?.message || '加载对话失败'
    conversation.value = null
  } finally { isLoading.value = false }
}

async function sendFollowUp() {
  const text = (followUpText.value || '').trim()
  if (!text || !conversationId.value) return
  if (text.length > MAX_CHARS) { alert(`输入超过 ${MAX_CHARS} 字，请缩短后再发送`); return }
  try {
    // 为了更好的 UX：不要把 isLoading 用作整体页面遮罩，使用局部加载指示（此处仍设置 isLoading）
    isLoading.value = true
    await historyStore.sendMessage(conversationId.value, text)
    followUpText.value = ''
    conversation.value = historyStore.getConversationById(conversationId.value)
    if (!conversation.value || !(conversation.value.messages && conversation.value.messages.length)) {
      await loadConversation()
    }
  } catch (e) {
    console.error('Failed to send follow up:', e)
    alert('发送失败，请稍后重试')
  } finally { isLoading.value = false }
}

function goToHome() { router.push('/') }

onMounted(() => { loadConversation() })

watch(() => conversationId.value, () => { loadConversation() })
</script>

<!-- 复用首页 Home.css 的布局与变量；对话泡泡样式来自 Conversation.css（由 ConversationHistory 引入） -->
<style src="@/style/Home.css"></style>
<style src="@/style/Conversation.css"></style>

<style>
.back-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: linear-gradient(135deg, var(--primary-light) 0%, rgba(139, 92, 246, 0.08) 100%);
  color: var(--primary);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all .2s ease;
}

.back-btn .icon {
  width: 18px;
  height: 18px;
}

.back-btn:hover {
  transform: translateY(-1px);
  border-color: var(--primary);
  box-shadow: 0 6px 16px rgba(139, 92, 246, 0.15);
}

.back-btn:active {
  transform: translateY(0);
  box-shadow: 0 2px 8px rgba(139, 92, 246, 0.12);
}
</style>





