<script lang="ts">
  let {
    on,
    label,
    disabled = false,
    onchange,
  }: { on: boolean; label: string; disabled?: boolean; onchange: (on: boolean) => void } = $props();
</script>

<button
  class="switch" class:on role="switch" aria-checked={on} aria-label={label} {disabled}
  onclick={() => onchange(!on)}
><span></span></button>

<style>
  .switch {
    position: relative; flex: none; width: 64px; height: 36px; padding: 0; border: 0; border-radius: 999px;
    cursor: pointer; background: var(--surface-2); box-shadow: inset 0 0 0 2px var(--muted);
  }
  .switch:disabled { opacity: 0.5; cursor: default; }
  .switch span {
    position: absolute; top: 4px; left: 4px; width: 28px; height: 28px; border-radius: 50%;
    background: var(--muted); transition: transform 0.15s, background 0.15s;
  }
  .switch.on { background: color-mix(in srgb, var(--home) 35%, var(--surface-2)); box-shadow: inset 0 0 0 2px var(--home); }
  .switch.on span { transform: translateX(28px); background: var(--home); }
</style>
