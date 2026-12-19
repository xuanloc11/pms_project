import { useCallback, useReducer } from 'react'

function history(state, action) {
  const { past, current, future } = state
  switch (action.type) {
    case 'load':
      return { past: [], current: action.value, future: [] }
    case 'sync':
      return { past, current: action.value, future }
    case 'undo':
      return past.length
        ? { past: past.slice(0, -1), current: past.at(-1), future: [current, ...future] }
        : state
    case 'redo':
      return future.length
        ? { past: [...past, current], current: future[0], future: future.slice(1) }
        : state
    case 'edit': {
      const next = typeof action.value === 'function' ? action.value(current) : action.value
      if (next === current) return state
      const merge = action.field && action.field === state.field && action.time - state.time < 900
      return {
        past: merge ? past : [...past.slice(-49), current],
        current: next,
        future: [],
        field: action.field,
        time: action.time,
      }
    }
    default:
      return state
  }
}

export default function useDraftHistory() {
  const [state, dispatch] = useReducer(history, { past: [], current: null, future: [] })
  return {
    document: state.current,
    loadDraft: useCallback((value) => dispatch({ type: 'load', value }), []),
    syncDraft: (value) => dispatch({ type: 'sync', value }),
    setDocument(value) {
      const element = window.document.activeElement
      const field = element?.matches(
        'textarea,input[type="text"],input:not([type]),input[type="color"]',
      )
        ? element
        : null
      dispatch({ type: 'edit', value, field, time: Date.now() })
    },
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
    undo: () => dispatch({ type: 'undo' }),
    redo: () => dispatch({ type: 'redo' }),
  }
}
