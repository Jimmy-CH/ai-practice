<template>
  <div class="workbench">
    <header class="workbench__header">
      <h1>多 Agent 调研工作台</h1>
      <span class="workbench__subtitle">本地资料库 · 大纲确认 · 带引用报告</span>
    </header>
    <main class="workbench__body">
      <DocumentPanel />
      <RunListPanel />
      <RunDetailPanel />
    </main>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount } from 'vue'
import DocumentPanel from './components/DocumentPanel.vue'
import RunListPanel from './components/RunListPanel.vue'
import RunDetailPanel from './components/RunDetailPanel.vue'
import { useRunsStore } from './stores/runs'

const runs = useRunsStore()

onBeforeUnmount(() => {
  runs.disconnect()
})
</script>
