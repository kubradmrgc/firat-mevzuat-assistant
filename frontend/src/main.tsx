import "@fontsource/ubuntu/400.css";
import "@fontsource/ubuntu/500.css";
import "@fontsource/ubuntu/700.css";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LOGO_URL, SITE_URL } from "./brand";
import { Chat } from "./components/Chat";

function Page() {
  return (
    <>
      <header className="site-header">
        <div className="container header-row">
          <a className="brand" href={SITE_URL}>
            <img src={LOGO_URL} alt="Fırat Üniversitesi Logo" height={40} />
            <div className="brand-title">
              <h1>Fırat Üniversitesi Mevzuat Asistanı</h1>
            </div>
          </a>
          <a className="header-button" href={SITE_URL}>
            Mevzuat Sistemi
          </a>
        </div>
      </header>
      <main className="container page-main">
        <span className="accent" aria-hidden="true" />
        <div className="card">
          <Chat />
        </div>
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Page />
  </StrictMode>,
);
