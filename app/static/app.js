// No inline scripts anywhere: the Content-Security-Policy forbids them.
let pending = 0;
const finishButtons = () => document.querySelectorAll("[data-finish]");

document.addEventListener("htmx:beforeRequest", () => {
  pending++;
  finishButtons().forEach((b) => (b.disabled = true)); // no "done" while a photo is uploading
});
document.addEventListener("htmx:afterRequest", (event) => {
  pending = Math.max(0, pending - 1);
  if (!pending) finishButtons().forEach((b) => (b.disabled = false));
  const element = event.detail.elt;
  if (element.type === "file") element.value = "";
  const banner = document.getElementById("net-error");
  if (banner) banner.hidden = event.detail.successful;
});

document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !window.confirm(question)) event.preventDefault();
});
