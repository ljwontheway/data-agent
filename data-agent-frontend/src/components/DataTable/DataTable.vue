<script setup lang="ts">
import { computed } from 'vue'

interface Props {
  columns: string[]
  data: any[]
  rowCount?: number
  loading?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  rowCount: undefined,
  loading: false,
})

const tableColumns = computed(() =>
  props.columns.map((col) => ({
    title: col,
    dataIndex: col,
    key: col,
    ellipsis: true,
    sorter: (a: any, b: any) => {
      const va = a[col]
      const vb = b[col]
      if (typeof va === 'number' && typeof vb === 'number') return va - vb
      return String(va).localeCompare(String(vb))
    },
  })),
)

const dataSource = computed(() =>
  props.data.map((row, index) => ({
    ...row,
    _rowKey: String(index),
  })),
)
</script>

<template>
  <a-table
    :columns="tableColumns"
    :data-source="dataSource"
    :loading="loading"
    row-key="_rowKey"
    size="small"
    :scroll="{ x: 'max-content', y: 400 }"
    :pagination="{ pageSize: 50, showSizeChanger: true, showTotal: (total: number) => `共 ${total} 条` }"
  >
    <template #footer>
      <a-typography-text type="secondary">共 {{ rowCount ?? data.length }} 条记录</a-typography-text>
    </template>
  </a-table>
</template>
