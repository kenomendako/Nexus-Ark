export function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

export function button(text, action, style = 'secondary') {
  const node = element('button', text, style + '-button');
  node.type = 'button';
  node.addEventListener('click', action);
  return node;
}

export function status() {
  const node = element('p', '', 'management-status sns-status');
  node.setAttribute('role', 'status');
  return node;
}

export function field(label, type = 'text', value = '', options = []) {
  const wrapper = element('label', label);
  const input = element(type === 'textarea' || type === 'select' ? type : 'input');
  if (input.tagName === 'INPUT') input.type = type;
  if (type === 'checkbox') {
    input.checked = Boolean(value);
    wrapper.prepend(input);
    wrapper.classList.add('sns-check');
  } else {
    for (const [id, title] of options) {
      const option = element('option', title);
      option.value = id;
      input.append(option);
    }
    input.value = value ?? '';
    wrapper.append(input);
  }
  return {wrapper, input};
}

export function credentials(keys, registered) {
  const grid = element('div', '', 'sns-fields');
  const fields = Object.entries(keys).map(([key, label]) => {
    const password = field(label, 'password');
    password.input.autocomplete = 'new-password';
    password.input.placeholder = registered(key) ? '登録済み' : '未登録';
    password.input.setAttribute('aria-description', password.input.placeholder);
    const clear = field(label + 'を削除', 'checkbox');
    clear.input.disabled = !registered(key);
    clear.input.addEventListener('change', () => {
      password.input.disabled = clear.input.checked;
      if (clear.input.checked) password.input.value = '';
    });
    const group = element('div', '', 'sns-form');
    group.append(password.wrapper, clear.wrapper);
    grid.append(group);
    return [key, password.input, clear.input];
  });
  return {grid, fields};
}

export function errorMessage(error) {
  return error.apiMessage || '操作を完了できませんでした。状態を更新して結果を確認してください。';
}

export function runAction(container, notice, operation) {
  if (container.dataset.snsBusy) return;
  const controls = [...container.querySelectorAll('input, select, textarea, button')]
    .filter(control => !control.disabled);
  container.dataset.snsBusy = 'true';
  container.setAttribute('aria-busy', 'true');
  for (const control of controls) control.disabled = true;
  notice.textContent = '処理中…';
  return (async () => {
    try {
      await operation();
    } catch (error) {
      notice.textContent = errorMessage(error);
    } finally {
      for (const control of controls) control.disabled = false;
      container.removeAttribute('aria-busy');
      delete container.dataset.snsBusy;
    }
  })();
}

export function formSection(title, ...contents) {
  const section = element('section', '', 'management-card sns-form');
  section.append(element('h3', title), ...contents);
  return section;
}

export function actionRow(...buttons) {
  const row = element('div', '', 'management-actions desktop-action-row');
  row.append(...buttons);
  return row;
}
