<script setup lang="ts">
import { computed, h } from 'vue'
import { message } from 'ant-design-vue'
import { BarChartOutlined } from '@ant-design/icons-vue'
import VChart from 'vue-echarts'

interface ChatMessageProps {
  role: 'user' | 'assistant' | 'system'
  content: string
  messageType?: string
  extraData?: any
  exportStatus?: 'idle' | 'submitting' | 'polling' | 'success' | 'failed'
}

const props = withDefaults(defineProps<ChatMessageProps>(), {
  messageType: 'text',
  extraData: null,
  exportStatus: 'idle',
})

const emit = defineEmits<{
  pinChart: [chartConfig: any, sql: string, dataSourceType: string, dataSourceId: number | null]
  requestAnalysis: [payload: { messageId: number; prompt: string }]
  exportData: [payload: { messageId: number }]
}>()

const isUser = computed(() => props.role === 'user')
const defaultAnalysisPrompt = '请分析这次查询结果的关键结论和可执行建议'

const columns = computed(() =>
  (props.extraData?.columns || []).map((col: string) => ({
    title: col,
    dataIndex: col,
    key: col,
    ellipsis: true,
    width: 120,
  })),
)

const dataSource = computed(() =>
  (props.extraData?.data || []).slice(0, 50).map((item: any, index: number) => ({
    ...item,
    _rowKey: String(index),
  })),
)

const copySql = async () => {
  if (!props.extraData?.sql) return
  await navigator.clipboard.writeText(props.extraData.sql)
  message.success('SQL 已复制')
}

const handleRequestAnalysis = () => {
  const messageId = Number(props.extraData?.message_id)
  if (!messageId) return
  emit('requestAnalysis', { messageId, prompt: defaultAnalysisPrompt })
}

const handleExportData = () => {
  const messageId = Number(props.extraData?.message_id)
  if (!messageId) return
  emit('exportData', { messageId })
}

const exportButtonLoading = computed(() =>
  props.exportStatus === 'submitting' || props.exportStatus === 'polling',
)

const exportButtonText = computed(() => {
  if (props.exportStatus === 'submitting' || props.exportStatus === 'polling') return '导出中...'
  if (props.exportStatus === 'success') return '已导出'
  if (props.exportStatus === 'failed') return '重试导出'
  return '导出 Excel'
})
</script>

<template>
  <div class="msg-wrap" :style="{ justifyContent: isUser ? 'flex-end' : 'flex-start' }">
    <div class="msg-inner" :style="{ maxWidth: isUser ? '70%' : '100%', width: isUser ? 'auto' : '100%' }">
      <a-typography-text type="secondary" class="msg-author">
        {{ isUser ? '我' : 'Data Agent' }}
      </a-typography-text>

      <a-card
        size="small"
        :body-style="{ padding: '12px 16px' }"
        :style="{
          background: isUser ? '#1677ff' : '#fff',
          borderRadius: '12px',
          border: isUser ? 'none' : '1px solid #f0f0f0',
        }"
      >
        <a-typography-paragraph :style="{ color: isUser ? '#fff' : '#333', marginBottom: 0, whiteSpace: 'pre-wrap' }">
          {{ content }}
        </a-typography-paragraph>

        <div v-if="messageType === 'query_result' && extraData" style="margin-top: 12px">
          <a-collapse v-if="extraData.sql" size="small" style="margin-bottom: 8px">
            <a-collapse-panel key="sql" header="查看生成的 SQL">
              <a-space style="margin-bottom: 8px">
                <a-tag color="blue">SQL</a-tag>
                <a-button size="small" @click="copySql">复制</a-button>
              </a-space>
              <pre class="sql-preview">{{ extraData.sql }}</pre>
            </a-collapse-panel>
          </a-collapse>

          <a-table
            v-if="extraData.data && extraData.data.length > 0"
            :columns="columns"
            :data-source="dataSource"
            size="small"
            :scroll="{ x: 'max-content', y: 300 }"
            :pagination="false"
            row-key="_rowKey"
            style="margin-bottom: 8px"
          >
            <template #footer>
              <a-typography-text type="secondary">
                共 {{ extraData.row_count || 0 }} 条记录
                {{ extraData.data.length < extraData.row_count ? `（显示前 ${extraData.data.length} 条）` : '' }}
              </a-typography-text>
            </template>
          </a-table>

          <a-card
            v-if="extraData.chart && extraData.chart.echarts_option"
            size="small"
            :title="extraData.chart.title || '数据可视化'"
            style="margin-top: 8px"
          >
            <template #extra>
              <a-button
                size="small"
                :icon="h(BarChartOutlined)"
                @click="emit('pinChart', extraData.chart, extraData.sql, extraData.data_source_type || '', extraData.data_source_id ?? null)"
              >
                钉到看板
              </a-button>
            </template>
            <VChart :option="extraData.chart.echarts_option" style="height: 300px" />
            <a-typography-text v-if="extraData.chart.insight" type="secondary" style="display: block; margin-top: 8px">
              {{ extraData.chart.insight }}
            </a-typography-text>
          </a-card>

          <div v-if="extraData.message_id" style="margin-top: 8px">
            <a-space wrap>
              <a-button
                size="small"
                type="primary"
                @click="handleRequestAnalysis"
              >
                分析这条结果
              </a-button>
              <a-button
                size="small"
                :loading="exportButtonLoading"
                :disabled="exportButtonLoading"
                @click="handleExportData"
              >
                {{ exportButtonText }}
              </a-button>
            </a-space>
          </div>
        </div>

        <div v-else-if="messageType === 'analysis' && extraData" style="margin-top: 12px">
          <a-typography-paragraph v-if="extraData.summary" style="margin-bottom: 8px">
            <strong>结论：</strong>{{ extraData.summary }}
          </a-typography-paragraph>
          <div v-if="extraData.insights?.length">
            <strong>关键洞察</strong>
            <a-list size="small" :data-source="extraData.insights">
              <template #renderItem="{ item }">
                <a-list-item>{{ item }}</a-list-item>
              </template>
            </a-list>
          </div>
          <div v-if="extraData.recommendations?.length" style="margin-top: 8px">
            <strong>运营建议</strong>
            <a-list size="small" :data-source="extraData.recommendations">
              <template #renderItem="{ item }">
                <a-list-item>{{ item }}</a-list-item>
              </template>
            </a-list>
          </div>
          <a-alert
            v-if="extraData.risks?.length"
            type="warning"
            show-icon
            style="margin-top: 8px"
            :message="`风险提示：${extraData.risks.join('；')}`"
          />
        </div>

      </a-card>
    </div>
  </div>
</template>

<style scoped>
.msg-wrap {
  display: flex;
  margin-bottom: 16px;
  width: 100%;
}

.msg-author {
  font-size: 12px;
  margin-bottom: 4px;
  display: block;
}

.sql-preview {
  background: #f6f8fa;
  padding: 12px;
  border-radius: 6px;
  font-size: 13px;
  overflow: auto;
}
</style>
