<script setup lang="ts">
import { h, onMounted, ref } from 'vue'
import { message as antMessage } from 'ant-design-vue'
import { ReloadOutlined, DeleteOutlined } from '@ant-design/icons-vue'
import VChart from 'vue-echarts'
import { getPanels, deletePanel, refreshPanel } from '../../services/api'

interface Panel {
  id: number
  title: string
  chart_config: Record<string, any>
  sql: string
  liveData?: any[]
}

const panels = ref<Panel[]>([])
const loading = ref(false)
const refreshingId = ref<number | null>(null)

const loadPanels = async () => {
  loading.value = true
  try {
    const res = await getPanels()
    panels.value = res.data || []
  } catch {
    antMessage.error('加载面板失败')
  } finally {
    loading.value = false
  }
}

onMounted(loadPanels)

const handleRefresh = async (panelId: number) => {
  refreshingId.value = panelId
  try {
    const res = await refreshPanel(panelId)
    if (res.data.success) {
      panels.value = panels.value.map((panel) =>
        panel.id === panelId
          ? {
              ...panel,
              liveData: res.data.data,
              chart_config: res.data.chart?.echarts_option || panel.chart_config,
            }
          : panel,
      )
      antMessage.success('数据已刷新')
    }
  } catch {
    antMessage.error('刷新失败')
  } finally {
    refreshingId.value = null
  }
}

const handleDelete = async (panelId: number) => {
  try {
    await deletePanel(panelId)
    panels.value = panels.value.filter((panel) => panel.id !== panelId)
    antMessage.success('已删除')
  } catch {
    antMessage.error('删除失败')
  }
}
</script>

<template>
  <div style="padding: 24px">
    <div class="header-wrap">
      <a-typography-title :level="4" style="margin: 0">数据看板</a-typography-title>
      <a-button :icon="h(ReloadOutlined)" :loading="loading" @click="loadPanels">刷新全部</a-button>
    </div>

    <a-empty v-if="panels.length === 0" description="暂无图表面板" style="margin-top: 100px">
      <a-typography-text type="secondary">在智能对话中生成图表后，点击“钉到看板”添加到这里</a-typography-text>
    </a-empty>

    <div v-else class="grid-wrap">
      <a-card v-for="panel in panels" :key="panel.id" :title="panel.title">
        <template #extra>
          <a-space>
            <a-button
              size="small"
              :icon="h(ReloadOutlined, { spin: refreshingId === panel.id })"
              @click="handleRefresh(panel.id)"
            />
            <a-popconfirm title="确定删除此面板？" @confirm="handleDelete(panel.id)">
              <a-button size="small" danger :icon="h(DeleteOutlined)" />
            </a-popconfirm>
          </a-space>
        </template>

        <VChart
          v-if="panel.chart_config && Object.keys(panel.chart_config).length > 0"
          :option="panel.chart_config"
          style="height: 300px"
        />
        <a-empty v-else description="无图表配置" />

        <a-typography-text v-if="panel.sql" type="secondary" class="sql-text">
          SQL: {{ panel.sql.substring(0, 100) }}...
        </a-typography-text>
      </a-card>
    </div>
  </div>
</template>

<style scoped>
.header-wrap {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}

.grid-wrap {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(500px, 1fr));
  gap: 16px;
}

.sql-text {
  font-size: 12px;
  display: block;
  margin-top: 8px;
}
</style>
