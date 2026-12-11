const clamp = value => Math.max(0, Math.min(1, Number(value)))
export function discPosition(value) {
  return value && Number.isFinite(value.x) && Number.isFinite(value.y)
    ? { x: clamp(value.x), y: clamp(value.y) } : { x: .5, y: .5 }
}

export function createDiscDrag(host, element, { position, onPosition = () => {} } = {}) {
  let enabled = false, drag = null, suppressClick = false, ratio = discPosition(position)
  function bounds() {
    const stage = host.getBoundingClientRect(), disc = element.getBoundingClientRect()
    return { stage, disc, x: Math.max(0, stage.width - disc.width - 24), y: Math.max(0, stage.height - disc.height - 24), padX: stage.width > disc.width + 24 ? 12 : 0, padY: stage.height > disc.height + 24 ? 12 : 0 }
  }
  function layout() {
    if (!enabled) return
    const b = bounds()
    element.style.left = `${b.padX + b.x * ratio.x}px`
    element.style.top = `${b.padY + b.y * ratio.y}px`
    element.style.transform = 'none'
  }
  function finish(event) {
    if (!drag || (event?.pointerId != null && event.pointerId !== drag.id)) return
    const previous = drag; drag = null
    if (element.hasPointerCapture?.(previous.id)) element.releasePointerCapture(previous.id)
    element.classList.remove('is-dragging')
    if (previous.moved) { suppressClick = true; onPosition({ ...ratio }) }
  }
  function down(event) {
    if (!enabled || drag || event.isPrimary === false || (event.button != null && event.button !== 0)) return
    const b = bounds()
    drag = { id: event.pointerId, startX: event.clientX, startY: event.clientY, offsetX: event.clientX - b.disc.left, offsetY: event.clientY - b.disc.top, moved: false }
    suppressClick = false
    element.setPointerCapture?.(event.pointerId)
    element.classList.add('is-dragging'); event.preventDefault()
  }
  function move(event) {
    if (!drag || event.pointerId !== drag.id) return
    if (Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) < 4 && !drag.moved) return
    drag.moved = true
    const b = bounds()
    ratio = { x: b.x ? clamp((event.clientX - b.stage.left - drag.offsetX - b.padX) / b.x) : .5, y: b.y ? clamp((event.clientY - b.stage.top - drag.offsetY - b.padY) / b.y) : .5 }
    layout(); event.preventDefault(); event.stopPropagation()
  }
  function key(event) {
    if (!enabled || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home'].includes(event.key)) return
    event.preventDefault(); event.stopPropagation()
    const step = event.shiftKey ? .1 : .025
    if (event.key === 'Home') ratio = { x: .5, y: .5 }
    else ratio = { x: clamp(ratio.x + (event.key === 'ArrowRight' ? step : event.key === 'ArrowLeft' ? -step : 0)), y: clamp(ratio.y + (event.key === 'ArrowDown' ? step : event.key === 'ArrowUp' ? -step : 0)) }
    layout(); onPosition({ ...ratio })
  }
  function click(event) { if (suppressClick) { suppressClick = false; event.preventDefault(); event.stopPropagation() } }
  const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(layout)
  observer?.observe(host); observer?.observe(element)
  for (const [name, fn] of [['pointerdown', down], ['pointermove', move], ['pointerup', finish], ['pointercancel', finish], ['lostpointercapture', finish], ['keydown', key]]) element.addEventListener(name, fn)
  element.addEventListener('click', click, true)
  return {
    setEnabled(value) { finish(); enabled = Boolean(value); if (enabled) layout(); else { element.style.left = ''; element.style.top = ''; element.style.transform = '' } },
    reset() { finish(); ratio = { x: .5, y: .5 }; layout(); onPosition({ ...ratio }) },
    destroy() { finish(); observer?.disconnect(); for (const [name, fn] of [['pointerdown', down], ['pointermove', move], ['pointerup', finish], ['pointercancel', finish], ['lostpointercapture', finish], ['keydown', key]]) element.removeEventListener(name, fn); element.removeEventListener('click', click, true) },
  }
}
