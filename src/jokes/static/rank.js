// The ranking interaction. The order of the tiles is the ranking: it is copied into the
// hidden rank_<joke id> inputs, which is what the server reads. See DESIGN.md, "Ranking page".
'use strict';
const list = document.getElementById('list');
const words = list.dataset;  // the page's texts, in the friend's language
const cards = () => [...list.children];
const all = document.getElementById('all');
const submit = document.getElementById('submit');
const dialog = document.getElementById('confirm');
const yes = document.getElementById('yes');

function renumber() {
  cards().forEach((card, i) => {
    card.querySelector('.pos').textContent = i + 1;
    card.querySelector('input[type=hidden]').value = i + 1;
  });
}
function setClosed(card, closed) {
  card.classList.toggle('closed', closed);
  const toggle = card.querySelector('.toggle');
  toggle.textContent = closed ? words.expand : words.collapse;
  toggle.setAttribute('aria-expanded', String(!closed));
}
function syncAll() {
  all.textContent = list.querySelector('.card:not(.closed)') ? words.collapseAll : words.expandAll;
}
function move(button) {
  const card = button.closest('.card');
  const up = button.classList.contains('up');
  const other = up ? card.previousElementSibling : card.nextElementSibling;
  if (!other) return;
  const before = button.getBoundingClientRect().top;
  if (up) other.before(card); else other.after(card);
  renumber();
  window.scrollBy(0, button.getBoundingClientRect().top - before);  // keep the button under the finger
}

list.addEventListener('click', e => {
  const button = e.target.closest('.mv');
  if (button) return move(button);
  const target = e.target.closest('.toggle, .preview');
  if (!target) return;
  const card = target.closest('.card');
  setClosed(card, !card.classList.contains('closed'));
  syncAll();
});
all.addEventListener('click', () => {
  const close = !!list.querySelector('.card:not(.closed)');
  cards().forEach(card => setClosed(card, close));
  syncAll();
});
submit.addEventListener('click', () => dialog.showModal());
document.getElementById('back').addEventListener('click', () => dialog.close());
yes.form.addEventListener('submit', () => { yes.disabled = true; });
window.addEventListener('pageshow', () => { yes.disabled = false; });

Sortable.create(list, {
  handle: '.handle', filter: '.mv', preventOnFilter: false, animation: 150, ghostClass: 'sortable-ghost',
  forceFallback: true, scrollSensitivity: 120, scrollSpeed: 14, onSort: renumber,
});
renumber();
submit.disabled = false;
