<script setup lang="ts">
import { RouterView } from 'vue-router'
import WorkbenchLayout from '../../../layouts/WorkbenchLayout.vue'
import TaskDrawer from './components/TaskDrawer.vue'
import { provideWorkbench } from './composables/useWorkbench'
const {tasks,taskCounts,busyTaskCount,tasksOpen,selectedIds,clearingJobs,clearTasks,cancelTask,syncAlertCount}=provideWorkbench()
</script>
<template>
  <WorkbenchLayout :selected-count="selectedIds.length" :busy-count="busyTaskCount" :sync-alert-count="syncAlertCount" @tasks="tasksOpen=true">
    <RouterView v-slot="{Component}"><KeepAlive><component :is="Component" /></KeepAlive></RouterView>
    <TaskDrawer :open="tasksOpen" :tasks="tasks" :counts="taskCounts" :clearing="clearingJobs" @clear="clearTasks" @cancel="cancelTask" @close="tasksOpen=false" />
  </WorkbenchLayout>
</template>
