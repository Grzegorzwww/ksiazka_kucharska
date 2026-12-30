import { ApiError, api } from '../api.js';
import { field } from '../components/form.js';
import { h } from '../dom.js';
import { pluralPl } from '../format.js';
import { navigate } from '../router.js';
import { session } from '../state.js';

const MINUTE_FORMS = ['minutę', 'minuty', 'minut'];

function safeTarget(next) {
  if (next && next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/login')) return next;
  return '/';
}

function loginErrorMessage(error) {
  if (error instanceof ApiError && error.status === 429 && error.retryAfter) {
    const minutes = Math.max(1, Math.ceil(error.retryAfter / 60));
    return `Zbyt wiele nieudanych prób logowania. Spróbuj ponownie za ${minutes} ${pluralPl(minutes, MINUTE_FORMS)}.`;
  }
  return error instanceof ApiError ? error.message : 'Nie udało się zalogować. Spróbuj ponownie.';
}

export async function mount(ctx) {
  ctx.setTitle('Logowanie');

  const username = h('input', {
    class: 'input',
    type: 'text',
    name: 'username',
    autocomplete: 'username',
    autocapitalize: 'none',
    autocorrect: 'off',
    spellcheck: 'false',
    maxlength: 50,
    enterkeyhint: 'next',
  });
  const password = h('input', {
    class: 'input',
    type: 'password',
    name: 'password',
    autocomplete: 'current-password',
    maxlength: 256,
    enterkeyhint: 'go',
  });
  const usernameField = field({ label: 'Login', required: true, control: username });
  const passwordField = field({ label: 'Hasło', required: true, control: password });

  const showPassword = h('input', { type: 'checkbox', id: 'show-password' });
  showPassword.addEventListener('change', () => {
    password.type = showPassword.checked ? 'text' : 'password';
  });

  const alertBox = h('div', { class: 'alert', role: 'alert', tabindex: '-1', hidden: true });
  const submit = h('button', { type: 'submit', class: 'btn btn--primary btn--block' }, 'Zaloguj się');

  const form = h(
    'form',
    { class: 'login__form', novalidate: true },
    alertBox,
    usernameField.el,
    passwordField.el,
    h('label', { class: 'check-inline', for: 'show-password' }, showPassword, 'Pokaż hasło'),
    submit,
  );

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    alertBox.hidden = true;
    usernameField.setError(username.value.trim() ? null : 'Podaj login.');
    passwordField.setError(password.value ? null : 'Podaj hasło.');
    const firstInvalid = !username.value.trim() ? username : !password.value ? password : null;
    if (firstInvalid) {
      firstInvalid.focus();
      return;
    }

    submit.disabled = true;
    submit.textContent = 'Logowanie…';
    try {
      const me = await api.login(username.value.trim(), password.value);
      session.user = me.username;
      navigate(safeTarget(ctx.query.get('next')), { replace: true });
    } catch (error) {
      alertBox.textContent = loginErrorMessage(error);
      alertBox.hidden = false;
      password.value = '';
      password.focus();
    } finally {
      submit.disabled = false;
      submit.textContent = 'Zaloguj się';
    }
  });

  ctx.root.append(
    h(
      'section',
      { class: 'login' },
      h(
        'div',
        { class: 'login__card' },
        h('div', { class: 'login__brand' }, h('span', { class: 'brand__mark', 'aria-hidden': 'true' })),
        h('h1', null, 'Książka Kucharska'),
        h('p', { class: 'login__lead' }, 'Prywatna książka kucharska. Zaloguj się, aby zobaczyć przepisy.'),
        form,
      ),
    ),
  );
  username.focus();
}
