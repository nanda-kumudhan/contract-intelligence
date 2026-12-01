import React, { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import Search from './Search'
import Details from './Details'
import Suppliers from './Suppliers'
import Expiry from './Expiry'
import Assistant from './Assistant'
import './style.css'

function App() {
  const [view, setView] = useState('search')
  const [supplier, setSupplier] = useState<string>()
  const [documentId, setDocumentId] = useState(new URLSearchParams(location.search).get('document'))
  useEffect(() => {
    const pop = () => setDocumentId(new URLSearchParams(location.search).get('document'))
    addEventListener('popstate', pop)
    return () => removeEventListener('popstate', pop)
  }, [])
  function open(id: string | null) {
    history.pushState(null, '', id ? '?document=' + id : location.pathname)
    setDocumentId(id); window.scrollTo(0, 0)
  }
  return <><a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header"><a className="brand" href="/">Contract Intelligence</a><span>UK procurement evidence</span></header>
    <nav aria-label="Research views">{[['search', 'Procurement search'], ['suppliers', 'Suppliers'], ['expiry', 'Expiry research'], ['assistant', 'Research assistant']].map(([id, label]) =>
      <button key={id} aria-current={view === id && !documentId ? 'page' : undefined} onClick={() => { open(null); setView(id); setSupplier(undefined) }}>{label}</button>)}</nav>
    <main id="main"><div hidden={Boolean(documentId) || view !== 'search'}><Search key={supplier} open={open} supplier={supplier} /></div>{documentId ? <Details key={documentId} id={documentId} back={() => open(null)} /> :
      view === 'suppliers' ? <Suppliers research={name => { setSupplier(name); setView('search') }} /> :
      view === 'expiry' ? <Expiry open={open} /> : view === 'assistant' ? <Assistant open={open} /> : null}</main>
    <footer>Find a Tender data · Open Government Licence v3.0 · Incomplete collected coverage · Local research tool</footer>
  </>
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)
