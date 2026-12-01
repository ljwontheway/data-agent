<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'

interface Props {
  title?: string
  option: Record<string, any>
  height?: number
  data?: any[]
  dataMapping?: {
    x_field?: string
    y_fields?: string[]
    series_field?: string
  }
}

const props = withDefaults(defineProps<Props>(), {
  title: '',
  height: 350,
  data: undefined,
  dataMapping: undefined,
})

const mergedOption = computed(() => {
  if (!props.option) return {}
  const option = { ...props.option }
  if (props.data && props.dataMapping) {
    const { x_field, y_fields, series_field } = props.dataMapping
    if (x_field && y_fields && y_fields.length > 0 && !series_field) {
      option.xAxis = { ...(option.xAxis || {}), data: props.data.map((row) => row[x_field]) }
      option.series = y_fields.map((yField) => ({
        ...(option.series?.[0] || {}),
        name: yField,
        data: props.data!.map((row) => row[yField]),
      }))
    }
  }
  return option
})
</script>

<template>
  <a-empty v-if="!option || Object.keys(option).length === 0" description="暂无图表配置" />
  <a-card v-else size="small" :title="title" :body-style="{ padding: '8px 12px' }">
    <VChart :option="mergedOption" :style="{ height: `${height}px` }" />
  </a-card>
</template>
