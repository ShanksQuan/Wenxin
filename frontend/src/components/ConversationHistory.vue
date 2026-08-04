<template>
  <div class="conversation-area">
    <div class="initial-hint" v-if="!conversationHistory || conversationHistory.length === 0">
      欢迎使用问心助手！请输入您想记录的事项或需要咨询的问题...
    </div>

    <div v-else class="messages-scroll" ref="scrollContainer">
      <div 
        v-for="(msg, index) in conversationHistory" 
        :key="msg.id || index"
        class="message-container"
        :class="{ 'user-message-container': msg.isUser }"
      >
        <!-- 助手消息 -->
        <template v-if="!msg.isUser">
          <div class="message-avatar">
            <img 
              :src="avatarConfig.assistant.src" 
              :alt="avatarConfig.assistant.alt"
              @error="handleImageError('assistant')"
            >
          </div>

          <div class="message-block">
            <div 
              class="message-content assistant-message"
              v-html="formatMessageContent(msg.content)"
              :class="{ short: isShort(msg.content) }"
            ></div>

            <MessageActions :message="msg" :conv-id="conversationId" />
          </div>
        </template>

        <!-- 用户消息 -->
        <template v-else>
          <div class="message-block user-message-block">
            <div 
              class="message-content user-message"
              :class="{ short: isShort(msg.content) }"
            >
              {{ msg.content }}
            </div>

            <MessageActions :message="msg" :conv-id="conversationId" />
          </div>

          <div class="message-avatar">
            <img 
              :src="avatarConfig.user.src" 
              :alt="avatarConfig.user.alt"
              @error="handleImageError('user')"
            >
          </div>
        </template>
      </div>

      <div v-if="shouldShowLoadingIndicator" class="message-container assistant loading-row">
        <div class="message-avatar">
          <img 
            :src="avatarConfig.assistant.src" 
            :alt="avatarConfig.assistant.alt"
            @error="handleImageError('assistant')"
          >
        </div>
        <div class="message-block">
          <div class="message-content assistant-message loading-bubble">
            <LoadingDots />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { defineProps, ref, onMounted, watch, nextTick, computed } from 'vue'
import MessageActions from '@/components/MessageActions.vue'
import LoadingDots from '@/components/Calendar/LoadingDots.vue'
import { useHistoryStore } from '@/stores/history.js'

const props = defineProps({
  conversationHistory: {
    type: Array,
    default: () => []
  },
  avatarConfig: {
    type: Object,
    default: () => ({
      user: { src: '', alt: '用户头像' },
      assistant: { src: '', alt: '助手头像' }
    })
  },
  conversationId: { type: [String, Number, null], default: null }
})

const historyStore = useHistoryStore()
const scrollContainer = ref(null)

onMounted(() => {
  scrollToBottom()
})

watch(() => props.conversationHistory.length, async () => {
  await nextTick()
  scrollToBottom()
})

function scrollToBottom() {
  try {
    const el = scrollContainer.value
    if (!el) return
    const nearBottom = (el.scrollHeight - el.clientHeight - el.scrollTop) < 80
    if (nearBottom || el.scrollTop === 0) {
      el.scrollTop = el.scrollHeight
    }
  } catch (e) {
    console.warn('scrollToBottom failed', e)
  }
}

const handleImageError = (type) => {
  console.warn(`${type}头像加载失败，使用默认头像`)
}

function formatMessageContent(raw) {
  if (raw == null) return ''
  const s = raw.toString()
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
  const withSpaces = s.replace(/ {2,}/g, (m) => {
    const extra = Math.min(m.length - 1, 2)
    return ' ' + '&nbsp;'.repeat(extra)
  })
  return withSpaces.replace(/\n/g, '<br/>')
}

/* 新增：当文本较短时返回 true（短文本阈值可调整）。
   逻辑：去掉空白后按字符数判断（中文直接按字符），阈值默认 6 */
function isShort(text) {
  if (text == null) return false
  const s = String(text).replace(/\s+/g, '')
  // 你可以把 6 改成 3/4 按你审美，当前取 6
  return s.length <= 6
}

const shouldShowLoadingIndicator = computed(() => {
  if (!historyStore) return false
  if (!historyStore.isLoading) return false
  if (!props.conversationId) return false
  return `${historyStore.currentConversationId}` === `${props.conversationId}`
})
</script>

<style>
@import '@/style/Conversation.css';

/* 局部微调（保留） */
.messages-scroll {
  overflow: visible;
  padding: 12px;
}
.loading-row .loading-bubble {
  display: inline-block;
  padding: 8px 12px;
  border-radius: 12px;
  background: #f3f4f6;
  min-width: 60px;
  text-align: center;
}
.initial-hint {
  color: #999;
  text-align: center;
  padding: 40px 20px;
  font-size: 14px;
}
</style>




