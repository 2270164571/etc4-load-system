export function useAnswerCarousel(move: (offset: number) => void) {
  let pointer: { id: number; x: number; y: number } | null = null

  function down(event: PointerEvent) {
    pointer = null
    if (event.pointerType === 'touch' && !(event.target as HTMLElement).closest('button,a,input,select,textarea,summary')) {
      pointer = { id: event.pointerId, x: event.clientX, y: event.clientY }
    }
  }

  function cancel() { pointer = null }

  function up(event: PointerEvent) {
    if (!pointer || pointer.id !== event.pointerId) return
    const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y
    cancel()
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy)) move(dx < 0 ? 1 : -1)
  }

  function keydown(event: KeyboardEvent) {
    if ((event.target as HTMLElement).closest('input,select,textarea,.answer-question-panel,.answer-reference-sentence,.answer-vocabulary-scope,summary') || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault()
      // Keep focus on the carousel when the focused slide becomes inert.
      if ((event.target as HTMLElement).matches('.answer-carousel-slide,.answer-detail-slide')) {
        (event.currentTarget as HTMLElement).querySelector<HTMLButtonElement>('.answer-carousel-controls>.icon-button')?.focus({ preventScroll: true })
      }
      move(event.key === 'ArrowLeft' ? -1 : 1)
    }
  }

  return { down, up, cancel, keydown }
}
