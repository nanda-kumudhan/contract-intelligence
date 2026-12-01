import { useState } from 'react'
import type { FormEvent } from 'react'
import { api, type SearchResult } from './api'
import { Results } from './components'

export default function Expiry({ open }: { open: (id: string) => void }) {
  const today = new Date().toISOString().slice(0, 10)
  const later = new Date(Date.now() + 180 * 86400000).toISOString().slice(0, 10)
  const [params, setParams] = useState<URLSearchParams | null>(null)
  const [result, setResult] = useState<SearchResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  async function load(next: URLSearchParams) {
    setParams(next); setLoading(true); setError('')
    try { setResult(await api<SearchResult>('/api/expiry?' + next)) } catch (error) { setError((error as Error).message) }
    finally { setLoading(false) }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = new URLSearchParams()
    for (const [key, value] of new FormData(event.currentTarget)) if (String(value)) next.set(key, String(value))
    next.set('end_from', next.get('end_from') + 'T00:00:00Z')
    next.set('end_to', next.get('end_to') + 'T23:59:59.999Z')
    void load(next)
  }
  return <>
    <header className="page-heading"><p className="eyebrow">Expiry research</p><h1>Research recorded contract end dates</h1><p>Find published contracts within an explicit end-date window.</p></header>
    <p className="notice">An end date is not a confirmed future tender opportunity. Contracts can be extended, replaced, terminated or inaccurately recorded. This sample does not cover every procurement process.</p>
    <form aria-label="Expiry filters" onSubmit={submit}><div className="filter-grid">
      <label>End date from (UTC)<input name="end_from" type="date" required defaultValue={today} /></label><label>End date to (UTC)<input name="end_to" type="date" required defaultValue={later} /></label>
      <label>Buyer<input name="buyer" /></label><label>Supplier<input name="supplier" /></label><label>Keywords<input name="q" /></label>
    </div><button className="primary mt-4" disabled={loading}>Find recorded expiries</button></form>
    {loading && <p role="status">Checking published end dates…</p>}{error && <p role="alert" className="error">{error}</p>}
    {!loading && !error && result && <Results result={result} open={open} offset={Number(params?.get('offset') || 0)} page={offset => { if (params) void load(new URLSearchParams({ ...Object.fromEntries(params), offset: String(offset) })) }} />}
  </>
}
