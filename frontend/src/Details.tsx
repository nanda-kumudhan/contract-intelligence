import { useEffect, useState } from 'react'
import { api, date, money, type ProcurementDocument, type HistoryResult } from './api'
import { Sources, ExternalLink } from './components'

export default function Details({ id, back }: { id: string; back: () => void }) {
  const [document, setDocument] = useState<ProcurementDocument | null>(null)
  const [history, setHistory] = useState<HistoryResult | null>(null)
  const [error, setError] = useState('')
  const [asOf, setAsOf] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    api<ProcurementDocument>('/api/documents/' + id, undefined, controller.signal).then(setDocument).catch(e => { if (e.name !== 'AbortError') setError(e.message) })
    return () => controller.abort()
  }, [id])
  useEffect(() => {
    if (!document) return
    const controller = new AbortController()
    setHistory(null); setError('')
    api<HistoryResult>('/api/processes/' + document.ocid + '/history' + (asOf ? '?as_of=' + encodeURIComponent(asOf + 'T23:59:59.999Z') : ''), undefined, controller.signal)
      .then(setHistory).catch(e => { if (e.name !== 'AbortError') setError(e.message) })
    return () => controller.abort()
  }, [document, asOf])
  const changes = history?.changes.filter(c => !['/id', '/date', '/tag', '/ocid'].includes(c.path))
  return <>
    <button className="back-button" onClick={back}>Back to research</button>
    {error && <p role="alert" className="error">{error}</p>}
    {!document && !error && <p role="status">Loading evidence…</p>}
    {document && <>
      <header className="page-heading"><p className="eyebrow">{document.kind} · {document.ocid}</p><h1>{document.title}</h1><p>Document version published {date(document.valid_from)}</p></header>
      <dl className="facts"><div><dt>Buyer</dt><dd>{document.buyer_name ?? 'Not published'}</dd></div><div><dt>Suppliers</dt><dd>{document.supplier_names.join('; ') || 'Not published'}</dd></div>
        <div><dt>{document.kind === 'tender' ? 'Estimated tender value' : `${document.kind} net amount`}</dt><dd>{money(document.amount, document.currency)}</dd></div>
        <div><dt>Recorded start / end</dt><dd>{date(document.start_date)} / {date(document.end_date)}</dd></div></dl>
      <p className="notice">Published end dates are research leads, not confirmed future tender opportunities. Missing values are not inferred.</p>
      <div className="document-layout"><section className="description-panel"><h2>Procurement description</h2><p className="description">{document.body}</p></section>
      <section className="source-panel"><h2>Government sources</h2><Sources sources={document.sources ?? []} /></section>
      </div><section className="history-panel"><h2>Publication history</h2><label>View history as published by (UTC)<input type="date" value={asOf} onChange={e => setAsOf(e.target.value)} /></label>
        <p className="muted">The selected document is shown above; the cutoff applies to the history below.</p>
        {history && <><ul className="timeline">{history.release_ids.map(release => <li key={release}><ExternalLink href={'https://www.find-tender.service.gov.uk/Notice/' + release}>{release}</ExternalLink></li>)}</ul>
          <details><summary>Coverage and reconstruction limits</summary><ul>{history.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul></details>
          <h3>Published changes</h3><p>Initial observations have an empty previous value. Publication time does not establish when a change took legal effect.</p>
          <div className="table-scroll"><table><thead><tr><th>Field</th><th>Before</th><th>After</th><th>Publication</th></tr></thead><tbody>
            {changes?.map((change, index) => <tr key={index}><td><code>{change.path}</code></td><td className="change-value">{JSON.stringify(change.before)}</td><td className="change-value">{JSON.stringify(change.after)}</td><td>{date(change.published_at)}<small>{change.release_id}</small></td></tr>)}
          </tbody></table></div></>}
      </section>
    </>}
  </>
}
