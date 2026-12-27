import {useCallback, useEffect, useState} from 'react'
import {apiFetch} from './api'

export function useResource<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => setRevision(r => r + 1), [])
  useEffect(() => {
    if (!path) {setData(null);setLoading(false);return}
    let cancelled = false
    setLoading(true); setError('')
    apiFetch<T>(path).then(result => {
      if (!cancelled) setData(result)
    }).catch(err => {
      if (!cancelled) {setError(err.message || 'Unable to load');setData(null)}
    }).finally(() => {if (!cancelled) setLoading(false)})
    return () => {cancelled = true}
  }, [path, revision])
  return {data, error, loading, reload}
}
