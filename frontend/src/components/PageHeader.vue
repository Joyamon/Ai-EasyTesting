<script setup>
defineProps({ title: String, desc: String })
</script>

<template>
  <div class="page-head">
    <div>
      <h1 class="page-title">{{ title }}</h1>
      <p v-if="desc" class="page-desc">{{ desc }}</p>
    </div>
    <div class="btn-row"><slot name="actions" /></div>
  </div>
</template>
