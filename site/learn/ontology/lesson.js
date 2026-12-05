const exercise = document.querySelector('[data-loan-example]');
const control = exercise.querySelector('button');
const status = exercise.querySelector('[role="status"]');
const loan = exercise.querySelector('[data-loan]');
const availability = exercise.querySelector('[data-availability]');
let returned = false;

control.addEventListener('click', () => {
  returned = !returned;
  const state = returned ? 'returned' : 'initial';
  loan.textContent = loan.dataset[state];
  availability.textContent = availability.dataset[state];
  status.textContent = status.dataset[state];
  control.textContent = control.dataset[state];
});
control.hidden = false;
