<script lang="ts">
  import { login } from '../lib/api';

  let { onsuccess, notice = '' }: { onsuccess: () => void; notice?: string } = $props();

  let user = $state('');
  let password = $state('');
  let error = $state('');
  let busy = $state(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = (await login(user.trim(), password)) ?? '';
    busy = false;
    if (!error) onsuccess();
  }
</script>

<main class="login">
  <form onsubmit={submit}>
    <div class="paw" aria-hidden="true">🐾</div>
    <h1>Kitty Kam</h1>
    <input
      name="username"
      autocomplete="username"
      autocapitalize="none"
      autocorrect="off"
      placeholder="Username"
      aria-label="Username"
      bind:value={user}
      required
    />
    <input
      name="password"
      type="password"
      autocomplete="current-password"
      placeholder="Password"
      aria-label="Password"
      bind:value={password}
      required
    />
    {#if error || notice}<p class="error" role="alert">{error || notice}</p>{/if}
    <button type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
  </form>
</main>

<style>
  .login { height: 100%; display: grid; place-content: center; padding: 24px; }
  form {
    display: flex; flex-direction: column; gap: 14px; width: min(360px, 100%);
    padding: 32px 28px; border-radius: var(--radius); background: var(--surface);
  }
  .paw { font-size: 3rem; text-align: center; line-height: 1; }
  h1 { margin: 0 0 8px; text-align: center; font-size: 1.6rem; }
  input {
    width: 100%; min-height: 52px; padding: 0 16px;
    border: 2px solid var(--surface-2); border-radius: 14px;
    background: var(--bg); color: var(--text); font: inherit; font-size: 1.05rem;
    /* The page disables text selection for touch; fields must stay editable. */
    -webkit-user-select: text; user-select: text;
  }
  input:focus { outline: none; border-color: var(--accent); }
  button {
    min-height: 56px; border: 0; border-radius: 14px; cursor: pointer;
    background: var(--accent); color: #000; font-weight: 700; font-size: 1.1rem;
  }
  button:disabled { opacity: 0.6; }
  .error { margin: 0; color: #ff8a80; text-align: center; }
</style>
