/*
 * Fırat Üniversitesi Mevzuat Asistanı - site içi pencere.
 * Kullanım (sitenin </body> etiketinden önce):
 *   <script src="https://ASISTAN-ADRESI/widget.js" defer></script>
 * Pencere bir iframe'dir; sitenin CSS'i ile asistanınki birbirini etkilemez.
 */
(function () {
  if (window.__fuMevzuatAsistani) return;
  window.__fuMevzuatAsistani = true;

  var script = document.currentScript;
  var base = new URL(".", script.src);
  var origin = base.origin;
  var red = "linear-gradient(135deg, #8B0000 0%, #660000 100%)";

  var button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-label", "Mevzuat Asistanını aç");
  button.setAttribute("aria-expanded", "false");
  button.title = "Mevzuat Asistanı";
  button.innerHTML =
    '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';
  Object.assign(button.style, {
    position: "fixed", right: "24px", bottom: "24px", zIndex: "2147483000", width: "60px", height: "60px",
    borderRadius: "50%", border: "0", background: red, color: "#fff", cursor: "pointer",
    display: "flex", alignItems: "center", justifyContent: "center",
    boxShadow: "0 8px 24px rgba(139, 0, 0, 0.35)", transition: "transform .2s ease",
  });

  var frame = null;

  function place() {
    if (!frame) return;
    var small = window.innerWidth < 640;
    Object.assign(frame.style, small
      ? { right: "0", bottom: "0", width: "100%", height: "100%", borderRadius: "0" }
      : { right: "24px", bottom: "96px", width: "420px", height: "min(680px, calc(100vh - 120px))", borderRadius: "20px" });
  }

  function open() {
    if (!frame) {
      frame = document.createElement("iframe");
      frame.src = new URL("widget.html", base).href;
      frame.title = "Fırat Üniversitesi Mevzuat Asistanı";
      Object.assign(frame.style, {
        position: "fixed", zIndex: "2147483001", border: "0", background: "#fff",
        boxShadow: "0 8px 24px rgba(0, 0, 0, 0.18)",
      });
      document.body.appendChild(frame);
      window.addEventListener("resize", place);
    }
    place();
    frame.style.display = "block";
    button.setAttribute("aria-expanded", "true");
    if (window.innerWidth < 640) button.style.display = "none";
    frame.focus();
  }

  function close() {
    if (!frame) return;
    frame.style.display = "none";
    button.style.display = "flex";
    button.setAttribute("aria-expanded", "false");
    button.focus();
  }

  button.addEventListener("click", function () {
    frame && frame.style.display !== "none" ? close() : open();
  });
  window.addEventListener("message", function (event) {
    if (event.origin === origin && event.data && event.data.type === "fu-mevzuat-asistani:close") close();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") close();
  });

  document.body.appendChild(button);
})();
