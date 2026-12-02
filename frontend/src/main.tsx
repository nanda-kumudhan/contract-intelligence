import React, { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import Search from './Search'
import Details from './Details'
import Suppliers from './Suppliers'
import Expiry from './Expiry'
import Assistant from './Assistant'
import './style.css'

const views = [['search', 'Procurement search'], ['suppliers', 'Suppliers'], ['expiry', 'Expiry research'], ['assistant', 'Research assistant']]
function currentView() {
  const view = new URLSearchParams(location.search).get('view')
  return views.some(([id]) => id === view) ? view! : 'search'
}
function App() {
  const [view, setView] = useState(currentView)
  const [supplier, setSupplier] = useState<string>()
  const [documentId, setDocumentId] = useState(new URLSearchParams(location.search).get('document'))
  useEffect(() => {
    const pop = () => {
      setDocumentId(new URLSearchParams(location.search).get('document'))
      setView(currentView())
    }
    addEventListener('popstate', pop)
    return () => removeEventListener('popstate', pop)
  }, [])
  function open(id: string | null) {
    const params = new URLSearchParams(location.search)
    if (id) params.set('document', id)
    else params.delete('document')
    history.pushState(null, '', '?' + params)
    setDocumentId(id)
    window.scrollTo(0, 0)
  }
  function navigate(next: string, sourceName?: string) {
    const params = new URLSearchParams(location.search)
    params.set('view', next)
    params.delete('document')
    if (sourceName) params.set('supplier', sourceName)
    history.pushState(null, '', '?' + params)
    setDocumentId(null)
    setView(next)
    setSupplier(sourceName)
    window.scrollTo(0, 0)
  }
  return <><a className="skip-link" href="#main">Skip to content</a>
    <aside className="workspace-nav">
      <a className="brand" href="/"><span className="brand-mark" aria-hidden="true">ci</span><span>Contract <br />Intelligence</span></a>
      <p className="nav-label">Research workspace</p>
      <nav aria-label="Research views">{views.map(([id, label], index) =>
        <button key={id} aria-current={view === id && !documentId ? 'page' : undefined} onClick={() => navigate(id)}><span className="nav-index" aria-hidden="true">0{index + 1}</span>{label}</button>)}</nav>
      <div className="workspace-note"><span className="connection-dot" aria-hidden="true" />Local workspace<p>Find a Tender publications<br />Source evidence retained</p></div>
    </aside>
    <div className="workspace-body"><header className="site-header"><span>UK public procurement</span><span>Collected records · incomplete coverage</span></header>
      <main id="main"><div hidden={Boolean(documentId) || view !== 'search'}><Search key={supplier} open={open} supplier={supplier} /></div>{documentId ? <Details key={documentId} id={documentId} back={() => open(null)} /> :
        view === 'suppliers' ? <Suppliers research={name => navigate('search', name)} /> :
        view === 'expiry' ? <Expiry open={open} /> : view === 'assistant' ? <Assistant open={open} /> : null}</main>
      <footer>Find a Tender · Open Government Licence v3.0<span>Published evidence, not legal verification</span></footer>
    </div>
  </>
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)
