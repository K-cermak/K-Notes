<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, call } from '@/api/client'
import type { components } from '@/api/schema'
import { useSubmit } from '@/composables/useSubmit'
import { useConfirmStore } from '@/stores/confirm'
import { useInstanceStore } from '@/stores/instance'
import { useSnackbarStore } from '@/stores/snackbar'
import UiButton from '@/components/ui/UiButton.vue'
import UiField from '@/components/ui/UiField.vue'
import UiInput from '@/components/ui/UiInput.vue'
import UiNotice from '@/components/ui/UiNotice.vue'
import { MB, mbText } from './storage'

const i18n = useI18n()
const confirm = useConfirmStore()
const snackbar = useSnackbarStore()
const instance = useInstanceStore()
const load = useSubmit()
const defaultLimitMb = ref('')
const defaultLimitSave = useSubmit()

type InstanceSettings = components['schemas']['InstanceSettings']
const LIMITS = {
  trash_retention_days: { min: 0, max: 3650 },
  max_image_mb: { min: 1, max: 100 },
  session_days: { min: 1, max: 3650 },
} as const
type LimitKey = keyof typeof LIMITS
const limitKeys = Object.keys(LIMITS) as LimitKey[]
const limits = ref<Record<LimitKey, string>>({
  trash_retention_days: '',
  max_image_mb: '',
  session_days: '',
})
const savedRetention = ref(0)
const limitErrors = ref<Partial<Record<LimitKey, string>>>({})
const limitsSave = useSubmit()

function showLimits(s: InstanceSettings): void {
  limits.value = {
    trash_retention_days: String(s.trash_retention_days),
    max_image_mb: String(s.max_image_mb),
    session_days: String(s.session_days),
  }
  savedRetention.value = s.trash_retention_days
  showHistory(s)
}

type HistoryMode = InstanceSettings['history_mode']
const HISTORY_MODES: HistoryMode[] = ['off', 'versions', 'days', 'unlimited']
const HISTORY_MAX = { versions: 1000, days: 3650 } as const
const historyForm = ref<{ mode: HistoryMode; limit: string }>({ mode: 'versions', limit: '' })
const savedHistory = ref<{ mode: HistoryMode; limit: number } | null>(null)
const historyError = ref<string | null>(null)
const historySave = useSubmit()

function showHistory(s: InstanceSettings): void {
  historyForm.value = { mode: s.history_mode, limit: String(s.history_limit) }
  savedHistory.value = { mode: s.history_mode, limit: s.history_limit }
}

/** The confirmation message when the new setting deletes kept versions, or null when it does not. */
function historyLoss(mode: HistoryMode, limit: number): string | null {
  const saved = savedHistory.value
  if (!saved || saved.mode === 'off' || mode === 'unlimited') return null
  if (mode === 'off') return i18n.t('admin.history.deleteOff')
  if (saved.mode === mode && limit >= saved.limit) return null
  return i18n.t('admin.history.deleteFewer')
}

async function saveHistory(): Promise<void> {
  const { mode } = historyForm.value
  historyError.value = null
  let limit = savedHistory.value?.limit ?? 30
  if (mode === 'versions' || mode === 'days') {
    const text = historyForm.value.limit.trim()
    limit = Number(text)
    const max = HISTORY_MAX[mode]
    if (!text || !Number.isInteger(limit) || limit < 1 || limit > max) {
      historyError.value = i18n.t('admin.limits.range', { min: 1, max })
      return
    }
  }
  const loss = historyLoss(mode, limit)
  if (loss) {
    const sure = await confirm.ask({
      title: i18n.t('admin.history.deleteTitle'),
      message: loss,
      confirmLabel: i18n.t('admin.limits.shortenConfirm'),
      danger: true,
    })
    if (!sure) return
  }
  await historySave.run(async () => {
    const body = { history_mode: mode, history_limit: limit }
    showHistory(await call(() => api.PATCH('/api/v1/admin/settings', { body })))
    await instance.load()
  })
  if (!historySave.error.value) snackbar.show(i18n.t('common.saved'))
}

async function refresh(): Promise<void> {
  await load.run(async () => {
    const s = await call(() => api.GET('/api/v1/admin/settings'))
    defaultLimitMb.value = mbText(s.default_storage_limit_bytes)
    showLimits(s)
  })
}

async function saveDefaultLimit(): Promise<void> {
  const text = defaultLimitMb.value.trim().replace(',', '.')
  const bytes = text ? Math.round(Number(text) * MB) : null
  if (bytes !== null && (!Number.isFinite(bytes) || bytes < 0)) return
  await defaultLimitSave.run(async () => {
    const result = await call(() =>
      api.PATCH('/api/v1/admin/settings', { body: { default_storage_limit_bytes: bytes } }),
    )
    defaultLimitMb.value = mbText(result.default_storage_limit_bytes)
  })
  if (!defaultLimitSave.error.value) snackbar.show(i18n.t('common.saved'))
}

async function saveLimits(): Promise<void> {
  const body = {} as Record<LimitKey, number>
  limitErrors.value = {}
  for (const key of limitKeys) {
    const value = Number(limits.value[key].trim())
    const { min, max } = LIMITS[key]
    if (!limits.value[key].trim() || !Number.isInteger(value) || value < min || value > max)
      limitErrors.value[key] = i18n.t('admin.limits.range', { min, max })
    body[key] = value
  }
  if (Object.keys(limitErrors.value).length) return
  const retention = body.trash_retention_days
  // Notes past the new period are purged within the hour, with no way back.
  if (retention > 0 && (savedRetention.value === 0 || retention < savedRetention.value)) {
    const sure = await confirm.ask({
      title: i18n.t('admin.limits.shortenTitle'),
      message: i18n.t('admin.limits.shortenMessage', { days: retention }, retention),
      confirmLabel: i18n.t('admin.limits.shortenConfirm'),
      danger: true,
    })
    if (!sure) return
  }
  await limitsSave.run(async () => {
    showLimits(await call(() => api.PATCH('/api/v1/admin/settings', { body })))
    await instance.load()
  })
  if (!limitsSave.error.value) snackbar.show(i18n.t('common.saved'))
}

onMounted(refresh)
</script>

<template>
  <UiNotice v-if="load.error.value" tone="error">{{ load.error.value }}</UiNotice>

  <section class="flex flex-col gap-3">
    <h2 class="ui-section-title">{{ $t('admin.storage.title') }}</h2>
    <form @submit.prevent="saveDefaultLimit">
      <UiField
        :label="$t('admin.storage.defaultLabel')"
        for="default-limit"
        :hint="$t('admin.storage.defaultHint')"
        class="sm:w-80"
      >
        <div class="ui-input-row">
          <UiInput id="default-limit" v-model="defaultLimitMb" inputmode="decimal" />
          <UiButton type="submit">{{ $t('common.save') }}</UiButton>
        </div>
      </UiField>
    </form>
    <UiNotice v-if="defaultLimitSave.error.value" tone="error">
      {{ defaultLimitSave.error.value }}
    </UiNotice>
  </section>

  <section class="flex flex-col gap-3" data-testid="instance-limits">
    <h2 class="ui-section-title">{{ $t('admin.limits.title') }}</h2>
    <form class="flex flex-col gap-4 sm:w-80" novalidate @submit.prevent="saveLimits">
      <UiField
        v-for="key in limitKeys"
        :key="key"
        :label="$t(`admin.limits.${key}.label`)"
        :for="`limit-${key}`"
        :hint="$t(`admin.limits.${key}.hint`)"
        :error="limitErrors[key]"
      >
        <UiInput
          :id="`limit-${key}`"
          v-model="limits[key]"
          inputmode="numeric"
          :invalid="!!limitErrors[key]"
        />
      </UiField>
      <UiNotice v-if="limitsSave.error.value" tone="error">{{ limitsSave.error.value }}</UiNotice>
      <UiButton type="submit" class="self-start" :disabled="limitsSave.pending.value">
        {{ $t('common.save') }}
      </UiButton>
    </form>
  </section>

  <section class="flex flex-col gap-3" data-testid="history-settings">
    <h2 class="ui-section-title">{{ $t('admin.history.title') }}</h2>
    <p class="text-muted">{{ $t('admin.history.description') }}</p>
    <form
      v-if="savedHistory"
      class="flex flex-col gap-4 sm:w-80"
      novalidate
      @submit.prevent="saveHistory"
    >
      <UiField :label="$t('admin.history.mode')" for="history-mode">
        <select id="history-mode" v-model="historyForm.mode" class="ui-select">
          <option v-for="mode in HISTORY_MODES" :key="mode" :value="mode">
            {{ $t(`admin.history.modes.${mode}`) }}
          </option>
        </select>
      </UiField>
      <UiField
        v-if="historyForm.mode === 'versions' || historyForm.mode === 'days'"
        :label="$t(`admin.history.${historyForm.mode}Label`)"
        for="history-limit"
        :error="historyError ?? undefined"
      >
        <UiInput
          id="history-limit"
          v-model="historyForm.limit"
          inputmode="numeric"
          :invalid="!!historyError"
        />
      </UiField>
      <UiNotice v-if="historySave.error.value" tone="error">
        {{ historySave.error.value }}
      </UiNotice>
      <UiButton type="submit" class="self-start" :disabled="historySave.pending.value">
        {{ $t('common.save') }}
      </UiButton>
    </form>
  </section>
</template>
