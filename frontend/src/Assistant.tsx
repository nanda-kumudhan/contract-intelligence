import { useState } from 'react'
import type { FormEvent } from 'react'
import { api, money, date, type Source } from './api'
import { Sources } from './components'

interface Evidence { document_id: string; ocid: string; title: string; snippet: string; amount: string | null; currency: string | null; end_date: string | null; value_kind: string; sources: Source[] }
interface Answer { mode: string; reason: string; claims: { text: string; citations: string[] }[]; evidence: Evidence[]; uncertainty: string; entailment_verified: boolean }

export default function Assistant({ open }: { open: (id: string) => void }) {
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoading(true); setError(''); setAnswer(null)
    const data = new FormData(event.currentTarget)
    try {
      setAnswer(await api<Answer>('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: data.get('question'), search: { mode: data.get('mode'), ...(data.get('buyer') ? { buyer: data.get('buyer') } : {}), ...(data.get('supplier') ? { supplier: data.get('supplier') } : {}) } }) }))
    } catch (error) { setError((error as Error).message) } finally { setLoading(false) }
  }
  return <>
    <header className="page-heading"><p className="eyebrow">Research assistant</p><h1>Ask a question. Inspect the evidence.</h1><p>Without a configured local model, this view retrieves relevant records and clearly labels the result.</p></header>
    <form onSubmit={submit}><label>Research question<textarea name="question" rows={3} required maxLength={1000} placeholder="Which suppliers appear in cloud hosting procurement records?" /></label>
      <div className="filter-grid"><label>Retrieval method<select name="mode" defaultValue="hybrid"><option value="keyword">Keyword</option><option value="semantic">Semantic</option><option value="hybrid">Hybrid</option></select></label>
        <label>Buyer filter<input name="buyer" /></label><label>Supplier filter<input name="supplier" /></label></div>
      <button className="primary mt-4" disabled={loading}>Research question</button></form>
    {loading && <p role="status">Retrieving procurement evidence…</p>}{error && <p role="alert" className="error">{error}</p>}
    {answer && <section aria-label="Research answer"><h2>{answer.mode === 'retrieval_only' ? 'Retrieval-only results' : answer.mode === 'abstained' ? 'Insufficient evidence' : 'Generated answer · review required'}</h2>
      <p>{answer.reason}</p><p className="notice">{answer.uncertainty} Citation existence alone does not verify factual support.</p>
      {answer.claims.map((claim, index) => <p key={index}>{claim.text} {claim.citations.map(id => <a key={id} href={'#evidence-' + id}>[{answer.evidence.findIndex(item => item.document_id === id) + 1}] </a>)}</p>)}
      <h3>Retrieved evidence</h3>{answer.evidence.length === 0 && <p>No matching evidence. Try broader terms or another retrieval method.</p>}
      {answer.evidence.map((item, index) => <article className="evidence-item" id={'evidence-' + item.document_id} key={item.document_id}>
        <h3>{index + 1}. <button className="text-link" onClick={() => open(item.document_id)}>{item.title}</button></h3><p>{item.snippet}</p>
        <p>{item.value_kind} net amount: {money(item.amount, item.currency)} · Recorded end: {date(item.end_date)}</p><Sources sources={item.sources} />
      </article>)}
    </section>}
  </>
}
