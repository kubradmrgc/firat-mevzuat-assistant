import "@fontsource/ubuntu/400.css";
import "@fontsource/ubuntu/500.css";
import "@fontsource/ubuntu/700.css";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LOGO_URL } from "./brand";
import { Chat } from "./components/Chat";
import { CloseIcon } from "./components/Icons";

// Pencere, sitedeki widget.js tarafından iframe içinde açılır; kapatma isteğini ona iletir.
const close = () => window.parent.postMessage({ type: "fu-mevzuat-asistani:close" }, "*");

function Widget() {
  return (
    <div className="widget">
      <header className="widget-header">
        <img src={LOGO_URL} alt="" height={30} />
        <h1>Mevzuat Asistanı</h1>
        <button type="button" className="icon-button" onClick={close} aria-label="Asistanı kapat">
          <CloseIcon size={20} />
        </button>
      </header>
      <Chat compact />
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Widget />
  </StrictMode>,
);

// Odak iframe içindeyken Esc tuşu sitenin sayfasına ulaşmaz; burada yakalanır.
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") close();
});
