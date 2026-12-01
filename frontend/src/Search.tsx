import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, type SearchResult } from './api'
import { Results } from './components'

export default function Search({ open, supplier }: { open: (id: string) => void; supplier?: string }) {
  const [params, setParams] = useState(new URLSearchParams(supplier ? { supplier } : {}))
  const [result, setResult] = useState<SearchResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const offset = Number(params.get('offset') || 0)
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setError('')
    api<SearchResult>('/api/search?' + params, undefined, controller.signal).then(setResult).catch(error => {
      if (error.name !== 'AbortError') setError(error.message)
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [params])
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget), next = new URLSearchParams()
    for (const [key, value] of data) {
      if (String(value)) next.set(key, String(value))
    }
    for (const key of ['published_from', 'published_to', 'end_from', 'end_to', 'as_of']) {
      if (next.get(key)) next.set(key, next.get(key) + (key.endsWith('_to') || key === 'as_of' ? 'T23:59:59.999Z' : 'T00:00:00Z'))
    }
    setParams(next)
  }
  return <>
    <header className="page-heading"><p className="eyebrow">Procurement research</p><h1>Search the published record</h1><p>Find buyers, suppliers and contracts. Every result links back to government evidence.</p></header>
    <form onSubmit={submit} className="search-form">
      <div className="search-line"><label className="grow">Search terms<input name="q" placeholder="Cloud hosting, software, migration…" /></label>
        <label>Method<select name="mode"><option value="keyword">Keyword</option><option value="semantic">Semantic</option><option value="hybrid">Hybrid</option></select></label>
        <button className="primary" type="submit">Search</button></div>
      <details><summary>Filter records</summary><div className="filter-grid">
        <label>Buyer<input name="buyer" /></label><label>Supplier<input name="supplier" defaultValue={supplier} /></label>
        <label>Category / CPV<input name="category" /></label>
        <label>Value type<select name="kind"><option value="">All types</option><option value="contract">Contract</option><option value="award">Award</option><option value="tender">Estimated tender</option></select></label>
        <label>Currency<select name="currency"><option value="">Any currency</option><option>GBP</option><option>EUR</option><option>USD</option></select></label>
        <label>Minimum net amount<input name="min_value" type="number" step="any" /></label><label>Maximum net amount<input name="max_value" type="number" step="any" /></label>
        <label>Published from (UTC)<input name="published_from" type="date" /></label><label>Published to (UTC)<input name="published_to" type="date" /></label>
        <label>End date from (UTC)<input name="end_from" type="date" /></label><label>End date to (UTC)<input name="end_to" type="date" /></label>
        <label>As published by (UTC)<input name="as_of" type="date" /></label>
      </div><p className="muted">Value filters require a currency. Missing values stay unknown. As-of views use collected publication history.</p></details>
    </form>
    {loading && <p role="status">Searching collected records…</p>}{error && <p role="alert" className="error">{error}</p>}
    {!loading && !error && result && <Results result={result} open={open} offset={offset} page={offset => setParams(new URLSearchParams({ ...Object.fromEntries(params), offset: String(offset) }))} />}
  </>
}
