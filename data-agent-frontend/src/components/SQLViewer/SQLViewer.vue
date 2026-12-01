<script setup lang="ts">
import { ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { Editor } from '@guolao/vue-monaco-editor'

interface Props {
  sql: string
  editable?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  editable: false,
})

const emit = defineEmits<{
  execute: [sql: string]
}>()

const editedSQL = ref(props.sql)

watch(
  () => props.sql,
  (value) => {
    editedSQL.value = value
  },
)

const handleCopy = async () => {
  await navigator.clipboard.writeText(editedSQL.value)
  message.success('SQL已复制到剪贴板')
}
</script>

<template>
  <a-card size="small" title="SQL 查询">
    <template #extra>
      <a-space>
        <a-button size="small" @click="handleCopy">复制</a-button>
        <a-button v-if="editable" size="small" type="primary" @click="emit('execute', editedSQL)">执行</a-button>
      </a-space>
    </template>
    <Editor
      v-if="editable"
      v-model:value="editedSQL"
      language="sql"
      theme="vs-dark"
      style="height: 200px"
      :options="{
        minimap: { enabled: false },
        fontSize: 13,
        lineNumbers: 'on',
        scrollBeyondLastLine: false,
        wordWrap: 'on',
      }"
    />
    <pre v-else class="sql-block">{{ sql }}</pre>
  </a-card>
</template>

<style scoped>
.sql-block {
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 12px;
  border-radius: 6px;
  font-size: 13px;
  overflow: auto;
  max-height: 200px;
}
</style>
