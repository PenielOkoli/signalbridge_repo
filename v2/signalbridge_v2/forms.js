document.addEventListener("submit", event => {
  const form = event.target;
  if (form.getAttribute("aria-busy") === "true") {
    event.preventDefault();
    return;
  }
  form.setAttribute("aria-busy", "true");
  const button = event.submitter;
  if (button) {
    button.dataset.original = button.textContent;
    button.textContent = "Working…";
    button.disabled = true;
  }
});
window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("button[data-original]")) {
    button.textContent = button.dataset.original;
    button.disabled = false;
    button.form.removeAttribute("aria-busy");
  }
});

// A passive check never renews an idle session. Auth pages also need fresh CSRF
// tokens when the dashboard restarts while a sign-in form is open.
(() => {
  const body = document.body, panel = document.getElementById("connection");
  const protectedPage = body.dataset.protected === "1";
  let busy = false, lost = false, generation = 0;
  function shield(on) {
    body.classList.toggle("locked", on);
    panel.hidden = !on;
  }
  async function check() {
    if (busy || document.hidden) return;
    busy = true;
    const epoch = generation;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 3000);
    try {
      const res = await fetch("/session-check", {cache:"no-store", mode:"same-origin",
        redirect:"error", signal:ctrl.signal});
      if (!res.ok) throw Error();
      const data = await res.json();
      if (epoch !== generation || document.hidden) return;
      if (!data.boot || typeof data.signed_in !== "boolean") throw Error();
      if (data.boot !== body.dataset.boot || (protectedPage && !data.signed_in)) {
        shield(true);
        location.replace(data.signed_in ? "/" : "/login");
      } else if (lost) {
        location.replace(location.href);
      } else {
        shield(false);
      }
    } catch {
      lost = true;
      panel.querySelector("h1").textContent = "Dashboard disconnected";
      shield(true);
    } finally {
      clearTimeout(timer);
      busy = false;
      if (generation !== epoch && !document.hidden) check();
    }
  }
  function suspend() {
    generation++;
    if (protectedPage) shield(true);
  }
  window.addEventListener("pagehide", suspend);
  window.addEventListener("pageshow", e => { if (e.persisted) check(); });
  document.addEventListener("visibilitychange", () => document.hidden ? suspend() : check());
  window.addEventListener("online", check);
  setInterval(check, 4000);
})();

if (document.getElementById("report-pending")) {
  let attempts=0;
  const poll=setInterval(async ()=>{
    if(document.hidden || ++attempts>30) return;
    try {
      const res=await fetch("/ai?poll=1",{mode:"same-origin",cache:"no-store",redirect:"error"});
      if (!res.ok) return;
      const page=new DOMParser().parseFromString(await res.text(),"text/html");
      if(page.querySelector("#manual") && !page.querySelector("#report-pending")){
        clearInterval(poll);
        location.reload();
      }
    } catch { /* Keep the manual refresh link available. */ }
  },4000);
}
