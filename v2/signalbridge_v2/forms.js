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
