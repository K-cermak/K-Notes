<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  DialogClose,
  DialogContent,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'
import { ArrowLeft, Check, Square } from '@lucide/vue'
import { api, call, Failure } from '@/api/client'
import type { components } from '@/api/schema'
import { deviceId } from '@/db/meta'
import { db, type RichDoc } from '@/db/schema'
import { useBackDismiss } from '@/composables/useBackDismiss'
import { useSubmit } from '@/composables/useSubmit'
import { useConfirmStore } from '@/stores/confirm'
import { useSnackbarStore } from '@/stores/snackbar'
import { useSyncStore } from '@/stores/sync'
import { iconButton } from '@/components/ui/menu'
import UiButton from '@/components/ui/UiButton.vue'
import UiNotice from '@/components/ui/UiNotice.vue'
import UiSpinner from '@/components/ui/UiSpinner.vue'
import RichTextView from './RichTextView'

type Summary = components['schemas']['HistoryVersionSummary']
type Version = components['schemas']['HistoryVersion']

/** Earlier versions of a note, kept on the server, to look at and restore (SPEC 5.8). */
const props = defineProps<{
  noteId: string
  /** Writes what an open editor holds, before the restore replaces it. */
  prepare?: () => Promise<void>
}>()
const open = defineModel<boolean>('open', { required: true })
useBackDismiss(
  () => open.value,
  () => (open.value = false),
)

const { t, d } = useI18n()
const confirm = useConfirmStore()
const snackbar = useSnackbarStore()
const sync = useSyncStore()
const versions = ref<Summary[] | null>(null)
const shown = ref<Version | null>(null)
const load = useSubmit({ network: 'history.offline' })
const restoring = useSubmit({ network: 'history.offline' })

watch(
  open,
  async (value) => {
    if (!value) return
    versions.value = null
    shown.value = null
    restoring.error.value = null
    await load.run(async () => {
      versions.value = await call(() =>
        api.GET('/api/v1/history/{note_id}', { params: { path: { note_id: props.noteId } } }),
      )
    })
  },
  { immediate: true },
)

async function show(id: string): Promise<void> {
  restoring.error.value = null
  await load.run(async () => {
    shown.value = await call(() =>
      api.GET('/api/v1/history/{note_id}/{version_id}', {
        params: { path: { note_id: props.noteId, version_id: id } },
      }),
    )
  })
}

async function restore(version: Version): Promise<void> {
  const sure = await confirm.ask({
    title: t('history.restoreTitle'),
    message: t('history.restoreMessage'),
    confirmLabel: t('history.restore'),
  })
  if (!sure) return
  const done = await restoring.run(async () => {
    await props.prepare?.()
    // Changes still on their way to the server would land after the restore and undo it.
    await sync.syncAndWait()
    if ((await db.outbox.count()) > 0) throw new Failure(null, 'unsent', 'Unsent changes')
    const device = await deviceId(db)
    await call(() =>
      api.POST('/api/v1/history/{note_id}/{version_id}/restore', {
        params: { path: { note_id: props.noteId, version_id: version.id } },
        body: { device_id: device },
      }),
    )
    await sync.syncAndWait()
  })
  if (!done && restoring.failure.value?.code === 'unsent') {
    restoring.error.value = t('history.unsent')
    return
  }
  if (!done) return
  open.value = false
  snackbar.show(t('history.restored'))
}

function when(at: number): string {
  return d(new Date(at), 'dateTime')
}
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogOverlay class="ui-overlay" />
      <DialogContent
        class="ui-dialog max-h-[80dvh] max-w-[480px] gap-0 p-0"
        :aria-describedby="undefined"
        data-testid="note-history"
      >
        <div class="flex items-center gap-1 px-4 pt-4 pb-2" :class="shown && 'ps-2'">
          <button
            v-if="shown"
            type="button"
            :class="iconButton"
            :aria-label="$t('history.allVersions')"
            :title="$t('history.allVersions')"
            data-testid="history-back"
            @click="((shown = null), (restoring.error.value = null))"
          >
            <ArrowLeft :size="18" />
          </button>
          <DialogTitle class="ui-dialog__title">
            {{ shown ? when(shown.edited_at) : $t('history.title') }}
          </DialogTitle>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
          <UiNotice v-if="load.error.value" tone="error">{{ load.error.value }}</UiNotice>
          <div v-else-if="versions === null" class="grid place-items-center py-6">
            <UiSpinner />
          </div>
          <template v-else-if="shown">
            <p v-if="shown.title" class="pb-2 font-semibold">{{ shown.title }}</p>
            <ul v-if="shown.type === 'checklist'" class="flex flex-col gap-1.5">
              <li
                v-for="(item, index) in shown.items"
                :key="index"
                class="flex items-start gap-2"
                :class="item.checked && 'text-muted line-through'"
              >
                <Check v-if="item.checked" :size="16" class="mt-0.5 shrink-0" />
                <Square v-else :size="16" class="mt-0.5 shrink-0" />
                <span class="min-w-0 break-words">{{ item.text }}</span>
              </li>
            </ul>
            <RichTextView v-else :doc="shown.content as RichDoc" data-testid="history-content" />
          </template>
          <p v-else-if="versions.length === 0" class="py-2 text-muted">
            {{ $t('history.empty') }}
          </p>
          <ul v-else class="-mx-2 flex flex-col" data-testid="history-versions">
            <li v-for="version in versions" :key="version.id">
              <button
                type="button"
                class="flex w-full cursor-pointer flex-col items-start gap-0.5 px-2 py-2 text-start hover:bg-[color-mix(in_srgb,var(--ink)_6%,transparent)]"
                data-testid="history-version"
                @click="show(version.id)"
              >
                <span class="ui-meta">{{ when(version.edited_at) }}</span>
                <span v-if="version.title" class="font-medium">{{ version.title }}</span>
                <span v-if="version.preview" class="line-clamp-2 text-muted">
                  {{ version.preview }}
                </span>
              </button>
            </li>
          </ul>
        </div>
        <UiNotice v-if="restoring.error.value" tone="error" class="mx-4 mb-3">
          {{ restoring.error.value }}
        </UiNotice>
        <div class="flex justify-end gap-2 border-t border-line px-2 py-2">
          <DialogClose class="ui-button ui-button--ghost text-ink">
            {{ $t('common.close') }}
          </DialogClose>
          <UiButton
            v-if="shown"
            variant="primary"
            :loading="restoring.pending.value"
            data-testid="history-restore"
            @click="restore(shown)"
          >
            {{ $t('history.restore') }}
          </UiButton>
        </div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
