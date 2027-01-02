<template>
  <div class="expandable-report">
    <div
      :id="contentId"
      class="content-window"
      :class="{ 'is-folded': overflowing && !expanded }"
      :style="{ height: `${expanded || !overflowing ? contentHeight : collapsedHeight}px` }"
    >
      <div ref="contentRef" class="report-content"><slot /></div>
    </div>
    <button
      v-if="overflowing"
      class="expand-toggle"
      :aria-expanded="expanded"
      :aria-controls="contentId"
      @click="expanded = !expanded"
    >
      {{ expanded ? '收起内容' : '展开完整内容' }}
      <el-icon :class="{ rotated: expanded }"><ArrowDown /></el-icon>
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'

const props = withDefaults(defineProps<{ contentId: string; collapsedHeight?: number }>(), {
  collapsedHeight: 160,
})
const expanded = ref(false)
const contentRef = ref<HTMLElement>()
const contentHeight = ref(props.collapsedHeight)
const overflowing = computed(() => contentHeight.value > props.collapsedHeight + 4)
let observer: ResizeObserver | undefined
onMounted(() => {
  const measure = () => { contentHeight.value = contentRef.value?.scrollHeight ?? 0 }
  measure()
  observer = new ResizeObserver(measure)
  if (contentRef.value) observer.observe(contentRef.value)
})
onUnmounted(() => observer?.disconnect())
</script>

<style scoped>
.content-window { position: relative; overflow: hidden; transition: height .48s cubic-bezier(.22, 1, .36, 1); }
.content-window::after { content: ''; position: absolute; inset: auto 0 0; height: 52px; background: linear-gradient(transparent, #fff); pointer-events: none; opacity: 0; transition: opacity .25s; }
.content-window.is-folded::after { opacity: 1; }
.report-content { display: flow-root; }
.expand-toggle { display: flex; align-items: center; justify-content: center; gap: 8px; width: 100%; border: 0; border-top: 1px solid #eef0f6; margin-top: 12px; padding: 13px 0 0; background: transparent; color: #6959cd; font: inherit; font-size: 12px; cursor: pointer; }
.expand-toggle:hover { color: #4433a7; }
.expand-toggle .el-icon { transition: transform .4s cubic-bezier(.22, 1, .36, 1); }
.expand-toggle .rotated { transform: rotate(180deg); }
.expand-toggle:focus-visible { outline: 2px solid #8475df; outline-offset: 4px; border-radius: 4px; }
@media (prefers-reduced-motion: reduce) { .content-window, .content-window::after, .expand-toggle .el-icon { transition: none; } }
</style>
