<script setup>
import { useRouter } from 'vue-router'
import VisioCallOverlay from '../components/VisioCallOverlay.vue'

const router = useRouter()

function onClose() {
  router.push('/')
}
</script>

<template>
  <VisioCallOverlay :standalone="true" @close="onClose" />
</template>
