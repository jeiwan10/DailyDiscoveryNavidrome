(function () {
  "use strict";
  if (document.getElementById("dd-footer-link")) return;
  var scriptEl = document.currentScript || document.getElementById("dd-footer-loader");
  var href = (scriptEl && scriptEl.getAttribute("data-dd-url")) || "/run/updatedailydiscovery/";
  try {
    var parsed = new URL(href, window.location.origin);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      href = "/run/updatedailydiscovery/";
    } else {
      href = parsed.href;
    }
  } catch (e) {
    href = "/run/updatedailydiscovery/";
  }
  var a = document.createElement("a");
  a.id = "dd-footer-link";
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.textContent = "daily update";
  a.style.cssText =
    "position:fixed;right:10px;bottom:6px;z-index:9999;font-size:11px;opacity:.65;color:inherit;text-decoration:underline;";
  (document.body || document.documentElement).appendChild(a);
})();
