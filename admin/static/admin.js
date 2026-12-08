// Ask before sending a form that has data-confirm="question" (e.g. deleting a room type).
document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !window.confirm(question)) event.preventDefault();
});
