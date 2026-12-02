import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'

interface Entity { id: number; company_number: string; verified: boolean; names: (string | null)[] }
interface Profile extends Entity { aliases: { original_name: string | null; method: string; evidence: Record<string, unknown>; ocid: string; release_id: string }[]; note: string }

export default function Suppliers({ research }: { research: (name: string) => void }) {
  const [entities, setEntities] = useState<Entity[]>([])
  const [profile, setProfile] = useState<Profile | null>(null)
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setError('')
    api<{ results: Entity[] }>('/api/suppliers?' + new URLSearchParams({ q: query, limit: '20', offset: String(offset) }), undefined, controller.signal)
      .then(result => setEntities(result.results)).catch(e => { if (e.name !== 'AbortError') setError(e.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [query, offset])
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProfile(null); setOffset(0)
    setQuery(String(new FormData(event.currentTarget).get('supplier')))
  }
  async function inspect(id: number) {
    setLoading(true); setError('')
    try { setProfile(await api<Profile>('/api/suppliers/' + id)) } catch (error) { setError((error as Error).message) }
    finally { setLoading(false) }
  }
  return <>
    <header className="page-heading"><p className="eyebrow">Supplier research</p><h1>Supplier identities and evidence</h1><p>Inspect source-declared company numbers and original names. Similar names are not silently merged.</p></header>
    <p className="notice">These associations are unverified unless explicitly marked otherwise. Suppliers without an unambiguous company number remain separate source records and can be found through procurement search.</p>
    <form className="search-line" onSubmit={submit}><label className="grow">Supplier name or company number<input name="supplier" /></label><button className="primary" disabled={loading}>Find suppliers</button></form>
    {loading && <p role="status">Loading suppliers…</p>}{error && <p role="alert" className="error">{error}</p>}
    {!loading && profile ? <section><button onClick={() => setProfile(null)}>Back to supplier list</button>
      <h2>Company number {profile.company_number}</h2><p>{profile.verified ? 'Externally verified' : 'Source-declared; not externally verified'}</p><p>{profile.note}</p>
      <h3>Original supplier aliases</h3><div className="table-scroll"><table><thead><tr><th>Source name</th><th>Matching evidence</th><th>Source release</th></tr></thead>
        <tbody>{profile.aliases.map((alias, index) => <tr key={index}><td>{alias.original_name ?? 'Name absent'}{alias.original_name && <small><button className="text-link" onClick={() => research(alias.original_name!)}>Research this source name</button></small>}</td>
          <td>{alias.method}<details><summary>Evidence</summary><pre>{JSON.stringify(alias.evidence, null, 2)}</pre></details></td><td>{alias.release_id}<small>{alias.ocid}</small></td></tr>)}</tbody></table></div>
    </section> : !loading && <>
      {entities.length ? <div className="table-scroll"><table><thead><tr><th>Company number</th><th>Published names</th><th>Identity status</th></tr></thead><tbody>
        {entities.map(entity => <tr key={entity.id}><td><button className="text-link" onClick={() => inspect(entity.id)}>{entity.company_number}</button></td><td>{entity.names.filter(Boolean).join('; ')}</td><td>{entity.verified ? 'Verified' : 'Unverified source identifier'}</td></tr>)}
      </tbody></table></div> : <p>No source-number associations match. Try procurement search to include unresolved suppliers.</p>}
      <div className="pagination"><button disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous suppliers</button><button disabled={entities.length < 20} onClick={() => setOffset(offset + 20)}>Next suppliers</button></div>
    </>}
  </>
}
