// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
const form = document.querySelector('#draft');
const inputs = form.elements;
const feedback = document.querySelector('#feedback');
inputs.second.addEventListener('input', () => inputs.second.setCustomValidity(''));
inputs.first.addEventListener('input', () => inputs.second.setCustomValidity(''));
form.addEventListener('submit', async event => {
  event.preventDefault();
  const value = key => inputs.namedItem(key).value.trim();
  for (const input of form.querySelectorAll('input, textarea')) {
    if (!input.value.trim()) {
      input.value = '';
      input.reportValidity();
      return;
    }
  }
  if (value('first') === value('second')) {
    inputs.second.setCustomValidity(form.dataset.distinct);
    inputs.second.reportValidity();
    return;
  }
  const button = form.querySelector('button');
  button.disabled = true;
  feedback.textContent = '';
  try {
    const response = await fetch('/try/first-definition.json');
    if (!response.ok) throw Error();
    const model = await response.json();
    model.owner = value('owner');
    const node = id => model.nodes.find(item => item.id === id);
    Object.assign(node('my-term'), {label:value('term'), definition:value('definition'), owner:model.owner});
    for (const [id, key] of [['first-field','first'], ['second-field','second']]) {
      Object.assign(node(id), {label:value(key), definition:value(key), owner:model.owner});
    }
    const url = URL.createObjectURL(new Blob([JSON.stringify(model, null, 2)], {type:'application/json'}));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'my-definition.json';
    document.body.append(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
    feedback.textContent = form.dataset.saved;
  } catch {
    feedback.textContent = form.dataset.error;
  } finally {
    button.disabled = false;
  }
});

form.querySelector('button').disabled = false;
