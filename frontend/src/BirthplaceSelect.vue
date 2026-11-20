<script setup lang="ts">
import { computed } from 'vue'
import { birthplaceName, matchBirthplace, provinces } from './birthplace'

const value = defineModel<string>({ required: true })
const matched = computed(() => matchBirthplace(value.value))
const county = computed(() => matched.value?.level === 'county' ? matched.value : undefined)
const city = computed(() => {
  const region = county.value ? county.value.parent : matched.value
  return region?.level === 'city' ? region : undefined
})
const province = computed(() => city.value?.parent ?? county.value?.parent ?? matched.value)
const cities = computed(() => province.value?.children.filter(region => region.level === 'city') ?? [])
const counties = computed(() => city.value?.children ?? province.value?.children.filter(region => region.level === 'county') ?? [])

function select(event: Event, parentCode = '') {
  const code = (event.target as HTMLSelectElement).value
  value.value = birthplaceName(code || parentCode)
}
</script>

<template>
  <fieldset class="birthplace-field">
    <legend>出生地</legend>
    <div class="birthplace-options">
      <select aria-label="出生地省份" :value="province?.code || ''" @change="select($event)">
        <option value="">省份</option>
        <option v-for="region in provinces" :key="region.code" :value="region.code">{{ region.name }}</option>
      </select>
      <select v-if="!province || cities.length" aria-label="出生地市级" :disabled="!cities.length" :value="city?.code || ''" @change="select($event, province?.code)">
        <option value="">市级</option>
        <option v-for="region in cities" :key="region.code" :value="region.code">{{ region.name }}</option>
      </select>
      <select aria-label="出生地区县" :disabled="!counties.length" :value="county?.code || ''" @change="select($event, city?.code || province?.code)">
        <option value="">区县</option>
        <option v-for="region in counties" :key="region.code" :value="region.code">{{ region.name }}</option>
      </select>
    </div>
  </fieldset>
</template>

<style scoped>
.birthplace-field { min-width: 0; border: 0; margin: 14px 0; padding: 0; color: var(--body); font-size: 15px; }
.birthplace-field legend { padding: 0; margin-bottom: 6px; }
.birthplace-options { display: flex; flex-wrap: wrap; gap: 6px; }
.birthplace-options select { flex: 1 1 100px; }
</style>
