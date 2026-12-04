<script lang="ts">
  import { access } from '../lib/access.svelte';
  import {
    addJournalEntry, deleteJournalEntry, getJournal, type JournalData, type JournalEntry,
    type JournalSummary,
  } from '../lib/api';
  import { QUICK, dayRange, dayTitle, describeEntry, duration } from '../lib/journal';
  import { presence } from '../lib/presence.svelte';

  const POLL_MS = 10_000;

  let daysAgo = $state(0);
  let data = $state<JournalData | null>(null);
  let failed = $state(false);
  let undo = $state<{ id: number; text: string } | null>(null);
  let undoTimer: ReturnType<typeof setTimeout> | undefined;

  const today = $derived(daysAgo === 0);
  const title = $derived(dayTitle(daysAgo, new Date()));
  // Newest first reads best for "what happened today".
  const entries = $derived([...(data?.entries ?? [])].reverse());

  async function load() {
    const mine = daysAgo;
    const { start, end } = dayRange(mine, new Date());
    try {
      const result = await getJournal(start, end);
      if (mine === daysAgo) data = result; // ignore a slow answer for a day we've left
      failed = false;
    } catch {
      failed = true;
    }
  }

  // Reload when the day changes; keep today fresh, including the moment a cat comes or goes.
  $effect(() => {
    void daysAgo;
    void load();
    const timer = daysAgo === 0 ? setInterval(load, POLL_MS) : undefined;
    const stopListening = presence.onChange(() => daysAgo === 0 && void load());
    return () => {
      clearInterval(timer);
      stopListening();
    };
  });

  async function add(kind: string) {
    try {
      const entry = await addJournalEntry(kind);
      undo = { id: entry.id, text: describeEntry(entry).text };
      clearTimeout(undoTimer);
      undoTimer = setTimeout(() => (undo = null), 8000);
      await load();
    } catch {
      failed = true;
    }
  }

  async function undoLast() {
    if (!undo) return;
    const { id } = undo;
    undo = null;
    clearTimeout(undoTimer);
    await deleteJournalEntry(id);
    await load();
  }

  const time = (e: JournalEntry) =>
    new Date(e.at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

  type CatDay = JournalSummary['cats'][string];

  function withUs(cat: CatDay): string {
    return cat.home_seconds + cat.away_seconds === 0
      ? 'Nothing to report yet'
      : `With us ${duration(cat.home_seconds)}`;
  }

  function awayLine(cat: CatDay): string {
    const parts: string[] = [];
    if (cat.away_seconds >= 60) parts.push(`away ${duration(cat.away_seconds)}`);
    if (cat.left) parts.push(`wandered off ${cat.left === 1 ? 'once' : `${cat.left} times`}`);
    return parts.join(' \u00b7 ');
  }
</script>

<section class="journal">
  <header>
    <button class="nav" aria-label="Previous day" onclick={() => daysAgo++}>◀</button>
    <h1>{title}</h1>
    <button class="nav" aria-label="Next day" disabled={today} onclick={() => daysAgo--}>▶</button>
  </header>

  {#if today && !access.readonly}
    <div class="quick" role="group" aria-label="Add to the journal">
      {#each QUICK as q (q.kind)}
        <button onclick={() => add(q.kind)}>
          <span class="icon">{q.icon}</span>
          <span>{q.label}</span>
        </button>
      {/each}
    </div>
  {/if}

  <div class="body">
    <aside class="summary" aria-label="Summary">
      {#each Object.entries(data?.summary.cats ?? {}) as [name, cat] (name)}
        <div class="cat">
          <strong>{name}</strong>
          <span>{withUs(cat)}</span>
          {#if awayLine(cat)}<span>{awayLine(cat)}</span>{/if}
        </div>
      {/each}
      {#if Object.keys(data?.summary.manual ?? {}).length}
        <div class="chips">
          {#each QUICK.filter((q) => data?.summary.manual[q.kind]) as q (q.kind)}
            <span class="chip">{q.icon} {data?.summary.manual[q.kind]}</span>
          {/each}
        </div>
      {/if}
    </aside>

    <ol class="timeline" aria-label="Journal entries">
      {#each entries as e (e.id)}
        {@const line = describeEntry(e)}
        <li class:tapped={e.source === 'manual'}>
          <time>{time(e)}</time>
          <span class="mark" aria-hidden="true">{line.icon}</span>
          <span class="text">{line.text}</span>
        </li>
      {:else}
        {#if data}
          <li class="empty">{today ? 'Nothing yet today.' : 'Nothing was written down this day.'}</li>
        {/if}
      {/each}
    </ol>
  </div>

  {#if failed}<p class="offline">Can't reach the server. Showing the last update.</p>{/if}
</section>

{#if undo}
  <div class="undo" role="status">
    <span>Added: {undo.text}</span>
    <button onclick={undoLast}>Undo</button>
  </div>
{/if}

<style>
  .journal { height: 100%; display: flex; flex-direction: column; gap: 14px; min-height: 0; }

  header { display: flex; align-items: center; justify-content: center; gap: 16px; }
  h1 { margin: 0; min-width: 12ch; text-align: center; font-size: clamp(1.4rem, 4vmin, 2rem); }
  .nav {
    width: 56px; height: 56px; border: 0; border-radius: 50%; cursor: pointer;
    background: var(--surface); font-size: 1.2rem; color: var(--text);
  }
  .nav:disabled { opacity: 0.25; cursor: default; }

  .quick { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
  .quick button {
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
    min-height: 96px; padding: 10px 6px; border: 2px solid var(--surface-2); border-radius: var(--radius);
    background: var(--surface); cursor: pointer; font-weight: 700; font-size: 1rem;
    transition: transform 0.08s, background 0.15s;
  }
  .quick button:active { transform: scale(0.95); background: var(--surface-2); border-color: var(--accent); }
  .icon { font-size: 2.2rem; line-height: 1; }

  .body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(220px, 1fr) 2fr; gap: 16px; }

  .summary {
    display: flex; flex-direction: column; gap: 12px; align-content: start;
    padding: 18px; border-radius: var(--radius); background: var(--surface); overflow-y: auto;
  }
  .cat { display: flex; flex-direction: column; gap: 2px; }
  .cat strong { font-size: 1.25rem; }
  .cat span { color: var(--muted); }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
  .chip { padding: 6px 12px; border-radius: 999px; background: var(--surface-2); font-size: 1rem; }

  .timeline {
    list-style: none; margin: 0; padding: 8px 18px; overflow-y: auto;
    border-radius: var(--radius); background: var(--surface);
  }
  li { display: grid; grid-template-columns: 5.5em 2em 1fr; align-items: center; gap: 10px; padding: 12px 0; border-bottom: 1px solid var(--surface-2); }
  li:last-child { border-bottom: 0; }
  time { color: var(--muted); font-variant-numeric: tabular-nums; }
  .mark { font-size: 1.5rem; text-align: center; }
  .text { font-size: 1.15rem; }
  .tapped .text { color: var(--accent); }
  .empty { display: block; padding: 28px 0; text-align: center; color: var(--muted); }

  .offline { margin: 0; text-align: center; color: var(--accent); font-size: 0.9rem; }

  .undo {
    position: fixed; z-index: 40; left: 50%; bottom: 24px; transform: translateX(-50%);
    display: flex; align-items: center; gap: 16px; padding: 10px 10px 10px 22px;
    border-radius: 999px; background: var(--surface-2); border: 2px solid var(--accent);
    box-shadow: 0 8px 40px rgb(0 0 0 / 0.5); white-space: nowrap; font-weight: 600;
  }
  .undo button {
    min-height: 44px; padding: 0 22px; border: 0; border-radius: 999px; cursor: pointer;
    background: var(--accent); color: #000; font-weight: 700; font-size: 1rem;
  }

  /* Phone portrait: stack everything and let the page scroll inside the screen. */
  @media (max-width: 720px), (orientation: portrait) {
    .journal { overflow-y: auto; }
    .quick { grid-template-columns: repeat(3, 1fr); }
    .quick button { min-height: 84px; }
    .body { grid-template-columns: 1fr; flex: none; }
    .summary, .timeline { overflow: visible; }
    .undo { bottom: calc(var(--nav-h) + 16px); max-width: calc(100% - 24px); }
  }
</style>
