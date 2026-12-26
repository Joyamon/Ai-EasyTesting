<script setup>
import { computed } from 'vue'
const props = defineProps({ verdict: { type: String, default: 'unknown' } })
const map = {
  pass: ['pass', '通过', '✓'],
  fail: ['fail', '失败', '✕'],
  unknown: ['unknown', '无法判定', '?'],
}
const info = computed(() => map[props.verdict] || map.unknown)
</script>

<template>
  <span class="badge" :class="`badge-${info[0]}`">{{ info[2] }} {{ info[1] }}</span>
</template>
