<script setup lang="ts">
/** The grab handle of a bottom sheet (.ui-sheet): dragged down far enough, it closes the sheet. */
const emit = defineEmits<{ close: [] }>()

let drag: { pointer: number; startY: number; sheet: HTMLElement; distance: number } | null = null

function down(event: PointerEvent): void {
  const sheet = (event.currentTarget as HTMLElement).closest<HTMLElement>('.ui-sheet')
  if (!sheet || drag) return
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  drag = { pointer: event.pointerId, startY: event.clientY, sheet, distance: 0 }
  sheet.style.transition = 'none'
}

function move(event: PointerEvent): void {
  if (!drag || event.pointerId !== drag.pointer) return
  drag.distance = Math.max(0, event.clientY - drag.startY)
  drag.sheet.style.transform = `translateY(${drag.distance}px)`
}

function up(event: PointerEvent): void {
  if (!drag || event.pointerId !== drag.pointer) return
  const { sheet, distance } = drag
  drag = null
  // A third of the sheet, or a good finger's length on a tall one.
  if (distance > Math.min(96, sheet.offsetHeight / 3)) {
    emit('close')
    return
  }
  sheet.style.transition = 'transform var(--motion-fast) var(--motion-ease)'
  sheet.style.transform = ''
}
</script>

<template>
  <div
    class="ui-sheet__handle"
    aria-hidden="true"
    data-testid="sheet-handle"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="up"
    @pointercancel="up"
  />
</template>
