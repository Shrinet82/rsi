// Progressive enhancement only: every form works without this file.
// 1. Mark the page as scripted so CSS can hide fallback Save buttons.
// 2. Forms marked data-autosubmit save as soon as a select changes (the property pills on a ticket).
document.documentElement.classList.add("js");
document.addEventListener("change", (event) => {
  const form = event.target.closest("form[data-autosubmit]");
  if (form && event.target.matches("select")) {
    form.requestSubmit();
  }
});
