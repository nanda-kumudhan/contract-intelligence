import type { Source } from './api'
import { date, money, type SearchResult } from './api'
import type { ReactNode } from 'react'

export function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  let valid = false
  try { valid = ['https:', 'http:'].includes(new URL(href).protocol) } catch { /* Missing source URL remains text. */ }
  return valid ? <a href={href} target="_blank" rel="noreferrer">{children}</a> : <span>{children}</span>
}
export function Sources({ sources }: { sources: Source[] }) {
  return <ul>{sources.map((source, index) => <li key={index}>
    <ExternalLink href={source.notice_url ?? source.source_url}>{source.release_id}</ExternalLink>
    <details><summary>Response integrity</summary><code>{source.body_sha256}</code><p><ExternalLink href={source.source_url}>Original API response</ExternalLink></p></details>
  </li>)}</ul>
}
export function Results({ result, open, offset, page }: { result: SearchResult; open: (id: string) => void; offset: number; page: (offset: number) => void }) {
  return <section aria-label="Search results">
    <p role="status" className="results-meta">{result.total} {result.total_is_bounded ? 'ranked candidates' : 'results'} · {result.coverage}</p>
    {result.results.length === 0 ? <p>No records match these filters. Try broader terms or a different search method.</p> :
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Procurement results table"><table><caption className="sr-only">Collected procurement records</caption>
        <thead><tr><th>Procurement</th><th>Buyer / supplier</th><th>Published value</th><th>Recorded end date</th></tr></thead>
        <tbody>{result.results.map(record => <tr key={record.id}>
          <td><button type="button" className="text-link" onClick={() => open(record.id)}>{record.title}</button><small>{record.kind} · published {date(record.valid_from)}</small></td>
          <td>{record.buyer_name ?? 'Buyer not published'}<small>{record.supplier_names.join('; ') || 'Supplier not published'}</small></td>
          <td className="amount">{money(record.amount, record.currency)}<small>{record.kind === 'tender' ? 'Estimated tender value' : `${record.kind} net amount`}</small></td>
          <td className="date-cell">{date(record.end_date)}</td>
        </tr>)}</tbody>
      </table></div>}
    <div className="pagination"><button type="button" disabled={offset === 0} onClick={() => page(Math.max(0, offset - 20))}>Previous</button>
      <span>Showing {result.total ? offset + 1 : 0}–{offset + result.results.length}</span>
      <button type="button" disabled={offset + 20 >= result.total || offset >= 880} onClick={() => page(offset + 20)}>Next</button></div>
  </section>
}
