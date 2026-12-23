import { useEffect, useRef, useState } from 'react'

// This is a display animation, never a transcript of the model's private reasoning.
export function useResponseProgress(duration = 12000) {
  const [stage, setStage] = useState(null)
  const running = useRef({
    started: 0,
    interval: null,
    timer: null,
    resultTimer: null,
    resolve: null,
  })

  function clear() {
    const state = running.current
    clearInterval(state.interval)
    clearTimeout(state.timer)
    clearTimeout(state.resultTimer)
    state.interval = state.timer = state.resultTimer = null
    state.resolve?.()
    state.resolve = null
  }
  function start() {
    clear()
    running.current.started = Date.now()
    setStage(0)
    if (duration > 0)
      running.current.interval = setInterval(
        () => {
          setStage(Math.min(3, Math.floor(((Date.now() - running.current.started) * 4) / duration)))
        },
        Math.max(100, duration / 4),
      )
  }
  async function wait() {
    const remaining = duration - (Date.now() - running.current.started)
    if (remaining > 0)
      await new Promise((resolve) => {
        running.current.resolve = resolve
        running.current.resultTimer = setTimeout(
          () => {
            clearInterval(running.current.interval)
            setStage(4)
          },
          Math.max(0, remaining - 500),
        )
        running.current.timer = setTimeout(resolve, remaining)
      })
  }
  function stop() {
    clear()
    setStage(null)
  }
  useEffect(() => clear, [])
  return { stage, start, wait, stop }
}
