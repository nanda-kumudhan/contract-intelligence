export interface ProcurementDocument {
  id: string; ocid: string; local_id: string; kind: 'contract' | 'award' | 'tender';
  title: string; body: string; buyer_name: string | null; supplier_names: string[];
  categories: string[]; amount: string | null; currency: string | null;
  start_date: string | null; end_date: string | null; valid_from: string;
  release_ids: string[]; payload: { warnings: string[]; record: Record<string, unknown> };
  sources?: Source[];
}
export interface Source { release_id: string; source_url: string; notice_url?: string; body_sha256: string }
export interface SearchResult { results: ProcurementDocument[]; total: number; total_is_bounded?: boolean; coverage: string }
export interface HistoryResult {
  release_ids: string[]; sources: Source[]; warnings: string[];
  changes: { path: string; before: unknown; after: unknown; release_id: string; published_at: string }[];
}
export async function api<T>(url: string, options?: RequestInit, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { ...options, signal })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status}). Check filters and the local service.`)
  }
  return response.json() as Promise<T>
}
export function date(value: string | null) {
  return value ? new Date(value).toLocaleDateString('en-GB', { timeZone: 'UTC' }) : 'Not published'
}
export function money(value: string | null, currency: string | null) {
  if (value === null) return 'Not published'
  const [integer, fraction] = value.split('.')
  return `${currency ?? 'Unknown currency'} ${integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}${fraction ? '.' + fraction : ''}`
}
