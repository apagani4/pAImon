import BackendStatus from './components/BackendStatus'

export default function App() {
  return (
    <div className="page-shell">
      <header className="site-header">
        <div className="brand" aria-label="pAImon">
          <span className="brand-mark" aria-hidden="true">p<span>.</span></span>
          <span>pAImon</span>
        </div>
        <span className="header-note">UN ESPACIO PARA APRENDER</span>
      </header>

      <main>
        <section className="intro" aria-labelledby="intro-title">
          <div className="intro-copy">
            <p className="eyebrow"><span className="eyebrow-line" /> APRENDER CON SENTIDO</p>
            <h1 id="intro-title">Entender es<br /><em>el primer paso.</em></h1>
            <p className="intro-description">
              Un espacio para explorar conceptos, practicar y construir conocimiento a tu ritmo.
            </p>
            <div className="subject-tag"><span aria-hidden="true">↳</span> IC10 · Seguretat Informàtica <span className="tag-divider">/</span> RA1</div>
          </div>
          <div className="intro-aside" aria-hidden="true">
            <span className="aside-label">APRENDIZAJE<br />EN PROCESO</span>
            <span className="aside-symbol">✳</span>
            <span className="aside-index">01 / 01</span>
          </div>
        </section>

        <div className="content-grid">
          <section className="unit-card" aria-labelledby="unit-title">
            <p className="eyebrow">TU PUNTO DE PARTIDA</p>
            <h2 id="unit-title">Una idea a la vez.</h2>
            <p>Empezamos con RA1 de Seguretat Informàtica. Esta primera versión prepara el espacio para seguir aprendiendo.</p>
            <div className="unit-footer"><span>IC10</span><span>RA1</span></div>
          </section>
          <BackendStatus />
        </div>
      </main>

      <footer className="site-footer"><span>pAImon <span className="footer-dot">●</span> Aprender, comprender, avanzar.</span><span>IC10 · RA1</span></footer>
    </div>
  )
}
