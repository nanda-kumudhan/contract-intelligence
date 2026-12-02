import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, type SearchResult } from './api'
import { Results } from './components'

function searchParams(supplier?: string) {
  const params = new URLSearchParams(location.search)
  params.delete('view'); params.delete('document')
  if (supplier) params.set('supplier', supplier)
  return params
}
export default function Search({ open, supplier }: { open: (id: string) => void; supplier?: string }) {
  const [params, setParams] = useState(() => searchParams(supplier))
  const [result, setResult] = useState<SearchResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const offset = Number(params.get('offset') || 0)
  useEffect(() => {
    const pop = () => setParams(searchParams())
    addEventListener('popstate', pop)
    return () => removeEventListener('popstate', pop)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setError('')
    api<SearchResult>('/api/search?' + params, undefined, controller.signal).then(setResult).catch(error => {
      if (error.name !== 'AbortError') setError(error.message)
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [params])
  function update(next: URLSearchParams) {
    history.pushState(null, '', '?' + new URLSearchParams({ view: 'search', ...Object.fromEntries(next) }))
    setParams(next)
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = new URLSearchParams()
    for (const [key, value] of new FormData(event.currentTarget)) if (String(value).trim()) next.set(key, String(value).trim())
    for (const key of ['published_from', 'published_to', 'end_from', 'end_to', 'as_of']) {
      if (next.get(key)) next.set(key, next.get(key) + (key.endsWith('_to') || key === 'as_of' ? 'T23:59:59.999Z' : 'T00:00:00Z'))
    }
    update(next)
  }
  const field = (name: string) => params.get(name) || ''
  return <>
    <header className="page-heading"><p className="eyebrow">Published procurement</p><h1>Search the published record</h1><p>Contracts, buyers and suppliers. Trace every result to its source.</p></header>
    <form key={params.toString()} onSubmit={submit} className="search-form" aria-label="Procurement search">
      <div className="search-line query-bar"><label className="grow">Search terms<input name="q" defaultValue={field('q')} placeholder="Search procurement records…" /></label>
        <label>Method<select name="mode" defaultValue={field('mode') || 'keyword'}><option value="keyword">Keyword</option><option value="semantic">Semantic</option><option value="hybrid">Hybrid</option></select></label>
        <button className="primary" type="submit" disabled={loading}>Search</button></div>
      <div className="research-layout"><aside className="filter-panel"><details open={matchMedia("(min-width: 761px)").matches}><summary>Filter records</summary><div className="filter-grid">
        <label>Buyer<input name="buyer" defaultValue={field('buyer')} /></label><label>Supplier<input name="supplier" defaultValue={field('supplier')} /></label>
        <label>Category / CPV<input name="category" defaultValue={field('category')} /></label>
        <label>Value type<select name="kind" defaultValue={field('kind')}><option value="">All types</option><option value="contract">Contract</option><option value="award">Award</option><option value="tender">Estimated tender</option></select></label>
        <label>Currency<select name="currency" defaultValue={field('currency')}><option value="">Any currency</option><option>GBP</option><option>EUR</option><option>USD</option></select></label>
        <div className="amount-range"><label>Minimum net amount<input name="min_value" type="number" min="0" step="any" defaultValue={field('min_value')} /></label><label>Maximum net amount<input name="max_value" type="number" min="0" step="any" defaultValue={field('max_value')} /></label></div>
      </div><details className="date-filters"><summary>Publication and dates</summary><div className="filter-grid">
        {([['published_from', 'Published from (UTC)'], ['published_to', 'Published to (UTC)'], ['end_from', 'End date from (UTC)'], ['end_to', 'End date to (UTC)'], ['as_of', 'As published by (UTC)']] as const).map(([name, label]) => <label key={name}>{label}<input name={name} type="date" defaultValue={field(name).slice(0, 10)} /></label>)}
      </div></details>
      <p className="filter-help">Amounts require a currency. Missing values remain unknown. Dates use collected publication history.</p>
      <div className="filter-actions"><button type="submit" disabled={loading}>Apply filters</button><button type="button" className="text-link" onClick={() => update(new URLSearchParams())}>Clear all</button></div></details></aside>
      <div className="results-panel" aria-busy={loading}>
        {loading && <p role="status" className="loading-state">Searching collected records…</p>}{error && <p role="alert" className="error">{error}</p>}
        {!loading && !error && result && <Results result={result} open={open} offset={offset} page={offset => update(new URLSearchParams({ ...Object.fromEntries(params), offset: String(offset) }))} />}
      </div></div>
    </form>
  </>
}
