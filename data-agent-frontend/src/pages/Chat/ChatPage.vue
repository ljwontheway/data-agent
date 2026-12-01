<script setup lang="ts">
import { computed, h, inject, nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { useRoute } from 'vue-router'
import { message as antMessage } from 'ant-design-vue'
import {
  SendOutlined,
  LoadingOutlined,
} from '@ant-design/icons-vue'
import ChatMessage from '../../components/ChatMessage/ChatMessage.vue'
import { sendMessage, getSessionMessages, getSkills, createPanel, requestAnalysis, submitExportTask, getExportTaskStatus } from '../../services/api'

interface MessageItem {
  role: 'user' | 'assistant'
  content: string
  messageType?: string
  extraData?: any
}

type ExportUiStatus = 'idle' | 'submitting' | 'polling' | 'success' | 'failed'

// ---- Inject shared state from App.vue ----
const activeSessionId = inject<Ref<string | undefined>>('activeSessionId')!
const loadSessions = inject<() => Promise<void>>('loadSessions')!
const newChatTrigger = inject<Ref<number>>('newChatTrigger')!
const selectSessionTrigger = inject<Ref<string>>('selectSessionTrigger')!

const messages = ref<MessageItem[]>([])
const inputValue = ref('')
const loading = ref(false)
const sessionId = ref<string>()
const pendingAnalysisSourceMessageId = ref<number | null>(null)
const messagesEndRef = ref<HTMLElement | null>(null)
const inputRef = ref<any>(null)
const delayedScrollTimer = ref<number | null>(null)
const exportPollingTimers = new Map<string, number>()
const exportStatusByMessageId = ref<Record<string, ExportUiStatus>>({})
const apiBase = import.meta.env.VITE_API_BASE_URL || '/api/data-agent/api/v1'

const route = useRoute()
const chatMode = computed<'analysis' | 'knowledge'>(() =>
  route.meta.chatMode === 'knowledge' ? 'knowledge' : 'analysis',
)
const skills = ref<Array<{ name: string; display_name?: string; description?: string; enabled?: boolean }>>([])
const skillCursor = ref(0)

const formatDate = (date: Date) => {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const shiftDate = (days: number) => {
  const date = new Date()
  date.setHours(0, 0, 0, 0)
  date.setDate(date.getDate() + days)
  return formatDate(date)
}

const knowledgeQuestions = [
  '什么是LTV',
  '什么是ROI',
  '什么是ARPU',
]

const quickQuestions = computed(() => {
  if (chatMode.value === 'knowledge') return knowledgeQuestions
  const yesterday = shiftDate(-1)
  const weekStart = shiftDate(-7)
  return [
    `查询${yesterday}日，游戏名称为王者荣耀的用户注册数指标`,
    `查询${weekStart}到${yesterday}日，游戏名称为王者荣耀的用户注册数指标，按日期分组`,
  ]
})
const inputPlaceholder = computed(() => {
  if (pendingAnalysisSourceMessageId.value) return '请输入对该查询结果的分析诉求...'
  return chatMode.value === 'analysis'
    ? '输入数据分析问题，用 /技能名 调用技能'
    : '输入你想查询的知识问题...'
})
const slashQuery = computed(() => {
  if (chatMode.value !== 'analysis' || !inputValue.value.startsWith('/')) return null
  if (inputValue.value.includes(' ')) return null
  return inputValue.value.slice(1).toLowerCase()
})
const filteredSkills = computed(() => {
  if (slashQuery.value === null) return []
  const query = slashQuery.value
  return skills.value.filter((skill) => {
    if (skill.enabled === false) return false
    const name = skill.name.toLowerCase()
    const label = (skill.display_name || '').toLowerCase()
    return name.includes(query) || label.includes(query)
  })
})

const applySkill = (name: string) => {
  inputValue.value = `/${name} `
  skillCursor.value = 0
  nextTick(() => inputRef.value?.focus?.())
}

onMounted(async () => {
  if (chatMode.value !== 'analysis') return
  try {
    const res = await getSkills()
    skills.value = res.data || []
  } catch {
    skills.value = []
  }
})

onBeforeUnmount(() => {
  exportPollingTimers.forEach((timer) => window.clearInterval(timer))
  exportPollingTimers.clear()
  if (delayedScrollTimer.value !== null) {
    window.clearTimeout(delayedScrollTimer.value)
    delayedScrollTimer.value = null
  }
})

const scrollToBottom = async () => {
  await nextTick()
  messagesEndRef.value?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  // 部分消息（例如表格/图表）会在下一帧继续撑高内容，补一次滚动以确保贴底。
  if (delayedScrollTimer.value !== null) {
    window.clearTimeout(delayedScrollTimer.value)
  }
  delayedScrollTimer.value = window.setTimeout(() => {
    messagesEndRef.value?.scrollIntoView({ behavior: 'auto', block: 'end' })
    delayedScrollTimer.value = null
  }, 120)
}

const loadSession = async (sid: string) => {
  try {
    const res = await getSessionMessages(sid)
    const orderedMessages = [...(res.data || [])].sort((a: any, b: any) => {
      const aTime = a.created_at ? new Date(a.created_at).getTime() : 0
      const bTime = b.created_at ? new Date(b.created_at).getTime() : 0
      if (aTime !== bTime) return aTime - bTime
      return (a.id || 0) - (b.id || 0)
    })

    messages.value = orderedMessages.map((m: any) => ({
      role: m.role,
      content: m.content,
      messageType: m.message_type,
      extraData: m.extra_data,
    }))
    sessionId.value = sid
    await scrollToBottom()
  } catch {
    antMessage.error('加载会话失败')
  }
}

// Watch sidebar triggers
watch(newChatTrigger, () => {
  messages.value = []
  sessionId.value = undefined
  pendingAnalysisSourceMessageId.value = null
  activeSessionId.value = undefined
})

watch(selectSessionTrigger, (sid) => {
  pendingAnalysisSourceMessageId.value = null
  if (sid) loadSession(sid)
})

const handleSend = async () => {
  const text = inputValue.value.trim()
  if (!text || loading.value) return
  const sourceMessageId = pendingAnalysisSourceMessageId.value

  if (sourceMessageId && !sessionId.value) {
    antMessage.warning('请先完成一次数据查询，再发起二次分析')
    pendingAnalysisSourceMessageId.value = null
    return
  }

  inputValue.value = ''
  messages.value.push({ role: 'user', content: text })
  loading.value = true
  await scrollToBottom()

  try {
    const res = sourceMessageId
      ? await requestAnalysis(sessionId.value!, sourceMessageId, text)
      : await sendMessage(text, sessionId.value, '', undefined, undefined, chatMode.value)
    const { session_id, response_text, response_type, data } = res.data
    if (!sessionId.value) {
      sessionId.value = session_id
      activeSessionId.value = session_id
    }

    messages.value.push({
      role: 'assistant',
      content: response_text,
      messageType: response_type,
      extraData: data,
    })
    if (sourceMessageId) pendingAnalysisSourceMessageId.value = null
    // Refresh sidebar session list
    loadSessions()
  } catch (error: any) {
    const errMsg = error.code === 'ECONNABORTED'
      ? '请求超时，可能是查询较复杂，请简化问题后重试'
      : error.response?.data?.detail || '请求失败，请重试'
    messages.value.push({ role: 'assistant', content: errMsg, messageType: 'error' })
    if (sourceMessageId) pendingAnalysisSourceMessageId.value = sourceMessageId
  } finally {
    loading.value = false
    await scrollToBottom()
  }
}

const handleRequestAnalysis = async (payload: { messageId: number; prompt: string }) => {
  pendingAnalysisSourceMessageId.value = payload.messageId
  if (!inputValue.value.trim()) inputValue.value = payload.prompt
  nextTick(() => {
    inputRef.value?.focus?.()
  })
}

const handleExportData = async (payload: { messageId: number }) => {
  const messageIdKey = String(payload.messageId)
  if (
    exportStatusByMessageId.value[messageIdKey] === 'submitting'
    || exportStatusByMessageId.value[messageIdKey] === 'polling'
  ) {
    antMessage.info('导出任务正在处理中，请稍候')
    return
  }

  exportStatusByMessageId.value[messageIdKey] = 'submitting'
  try {
    const submitRes = await submitExportTask(payload.messageId)
    const taskId = submitRes.data?.task_id
    if (!taskId) {
      exportStatusByMessageId.value[messageIdKey] = 'failed'
      antMessage.error('导出任务提交失败')
      return
    }

    exportStatusByMessageId.value[messageIdKey] = 'polling'
    antMessage.loading({ content: '导出任务已提交，正在准备文件...', key: `export-${taskId}`, duration: 0 })
    let pollCount = 0
    const maxPollCount = 80 // 80 * 1.5s ~= 120s
    const timer = window.setInterval(async () => {
      pollCount += 1
      try {
        const statusRes = await getExportTaskStatus(taskId)
        const status = statusRes.data?.status
        if (status === 'success') {
          window.clearInterval(timer)
          exportPollingTimers.delete(taskId)
          exportStatusByMessageId.value[messageIdKey] = 'success'
          antMessage.success({ content: '导出完成，开始下载', key: `export-${taskId}` })
          window.open(`${apiBase}/export/tasks/${taskId}/download`, '_blank')
        } else if (status === 'failed') {
          window.clearInterval(timer)
          exportPollingTimers.delete(taskId)
          exportStatusByMessageId.value[messageIdKey] = 'failed'
          antMessage.error({ content: statusRes.data?.error || '导出失败', key: `export-${taskId}` })
        } else if (pollCount >= maxPollCount) {
          window.clearInterval(timer)
          exportPollingTimers.delete(taskId)
          exportStatusByMessageId.value[messageIdKey] = 'failed'
          antMessage.error({ content: '导出超时，请稍后重试', key: `export-${taskId}` })
        }
      } catch {
        window.clearInterval(timer)
        exportPollingTimers.delete(taskId)
        exportStatusByMessageId.value[messageIdKey] = 'failed'
        antMessage.error({ content: '查询导出状态失败', key: `export-${taskId}` })
      }
    }, 1500)
    exportPollingTimers.set(taskId, timer)
  } catch (error: any) {
    exportStatusByMessageId.value[messageIdKey] = 'failed'
    antMessage.error(error.response?.data?.detail || '导出任务提交失败')
  }
}

const handlePinChart = async (chartConfig: any, sql: string, dataSourceType = '', dataSourceId: number | null = null) => {
  try {
    await createPanel({
      title: chartConfig.title || '数据图表',
      chart_config: JSON.stringify(chartConfig.echarts_option || {}),
      sql,
      data_source_id: dataSourceId,
      data_source_type: dataSourceType || 'clickhouse',
    })
    antMessage.success('已钉到数据看板')
  } catch {
    antMessage.error('钉到看板失败')
  }
}

const handleKeydown = (event: KeyboardEvent) => {
  if (filteredSkills.value.length && event.key === 'ArrowDown') {
    event.preventDefault()
    skillCursor.value = (skillCursor.value + 1) % filteredSkills.value.length
    return
  }
  if (filteredSkills.value.length && event.key === 'ArrowUp') {
    event.preventDefault()
    skillCursor.value = (skillCursor.value - 1 + filteredSkills.value.length) % filteredSkills.value.length
    return
  }
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    if (slashQuery.value !== null && filteredSkills.value.length) {
      applySkill(filteredSkills.value[skillCursor.value]?.name || filteredSkills.value[0].name)
      return
    }
    handleSend()
  }
}

watch(slashQuery, () => {
  skillCursor.value = 0
})

const clearPendingAnalysis = () => {
  pendingAnalysisSourceMessageId.value = null
}
</script>

<template>
  <div class="chat-page">
    <div class="messages-area">
      <div class="messages-content">
        <div v-if="messages.length === 0" class="empty-state">
          <a-typography-title :level="2" style="color: #1677ff; font-weight: 400; margin-bottom: 8px">Data Agent</a-typography-title>
          <a-typography-text type="secondary" style="font-size: 15px">
            {{ chatMode === 'analysis' ? '输入自然语言，开始数据分析' : '输入问题，搜索知识库' }}
          </a-typography-text>
          <div class="quick-questions">
            <a-button
              v-for="q in quickQuestions"
              :key="q"
              size="small"
              style="border-radius: 16px"
              @click="inputValue = q"
            >
              {{ q }}
            </a-button>
          </div>
        </div>

      <ChatMessage
        v-for="(msg, i) in messages"
        :key="i"
        :role="msg.role"
        :content="msg.content"
        :message-type="msg.messageType"
        :extra-data="msg.extraData"
        :export-status="msg.extraData?.message_id ? exportStatusByMessageId[String(msg.extraData.message_id)] || 'idle' : 'idle'"
        @pin-chart="handlePinChart"
        @request-analysis="handleRequestAnalysis"
        @export-data="handleExportData"
      />

      <div v-if="loading" class="loading-wrap">
        <a-spin :indicator="h(LoadingOutlined, { spin: true })" />
        <a-typography-text type="secondary" style="margin-left: 8px">
          {{ chatMode === 'analysis' ? '正在分析中...' : '正在检索知识库...' }}
        </a-typography-text>
      </div>
      <div ref="messagesEndRef" class="messages-end-anchor" />
    </div>
    </div>

    <div class="input-area">
      <div class="input-content">
        <div class="input-card">
          <a-alert
            v-if="pendingAnalysisSourceMessageId"
            type="info"
            show-icon
            style="margin-bottom: 10px"
            :message="`正在分析查询结果 #${pendingAnalysisSourceMessageId}`"
          >
            <template #action>
              <a-button size="small" type="link" @click="clearPendingAnalysis">取消</a-button>
            </template>
          </a-alert>
          <div v-if="filteredSkills.length" class="skill-picker">
            <button
              v-for="(skill, index) in filteredSkills"
              :key="skill.name"
              type="button"
              class="skill-option"
              :class="{ active: index === skillCursor }"
              @mousedown.prevent="applySkill(skill.name)"
            >
              <span class="skill-name">/{{ skill.name }}</span>
              <span class="skill-label">{{ skill.display_name || skill.description }}</span>
            </button>
          </div>
          <!-- Input Row -->
          <div class="input-row">
            <a-textarea
              ref="inputRef"
              v-model:value="inputValue"
              :placeholder="inputPlaceholder"
              :auto-size="{ minRows: 2, maxRows: 6 }"
              class="chat-input"
              @keydown="handleKeydown"
            />
          </div>
          <div class="input-actions">
            <a-typography-text type="secondary" style="font-size: 12px">Enter 发送，Shift+Enter 换行</a-typography-text>
            <a-button
              type="primary"
              shape="round"
              :icon="h(SendOutlined)"
              :loading="loading"
              :disabled="!inputValue.trim()"
              @click="handleSend"
            >
              发送
            </a-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chat-page {
  --chat-content-max-width: 800px;
  height: 100%;
  display: flex;
  flex-direction: column;
  background: #f5f5f5;
}

.messages-area {
  flex: 1;
  overflow: auto;
  padding: 24px 0;
}

.messages-content {
  width: 100%;
  max-width: var(--chat-content-max-width);
  margin: 0 auto;
  padding: 0 24px;
  box-sizing: border-box;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #999;
}

.quick-questions {
  margin-top: 24px;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
  max-width: 640px;
}

.loading-wrap {
  text-align: center;
  padding: 16px;
}

.messages-end-anchor {
  height: 1px;
}

.input-area {
  padding: 12px 0 20px;
  background: #f5f5f5;
}

.input-content {
  width: 100%;
  max-width: var(--chat-content-max-width);
  margin: 0 auto;
  padding: 0 24px;
  box-sizing: border-box;
}

.input-card {
  width: 100%;
  box-sizing: border-box;
  background: #fff;
  border-radius: 16px;
  border: 1px solid #e8e8e8;
  padding: 12px 16px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
  transition: border-color 0.2s, box-shadow 0.2s;
}

.input-card:focus-within {
  border-color: #1677ff;
  box-shadow: 0 2px 12px rgba(22, 119, 255, 0.15);
}

.skill-picker {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 8px;
  max-height: 180px;
  overflow: auto;
}

.skill-option {
  display: flex;
  gap: 12px;
  align-items: center;
  text-align: left;
  border: none;
  background: #fafafa;
  border-radius: 8px;
  padding: 8px 10px;
  cursor: pointer;
}

.skill-option.active,
.skill-option:hover {
  background: #e6f4ff;
}

.skill-name {
  color: #1677ff;
  font-weight: 500;
  flex-shrink: 0;
}

.skill-label {
  color: #666;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.input-row {
  width: 100%;
}

.chat-input {
  border: none !important;
  box-shadow: none !important;
  resize: none;
  padding: 4px 0;
  font-size: 14px;
}

.chat-input:focus {
  border: none !important;
  box-shadow: none !important;
}

.input-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
}
</style>
