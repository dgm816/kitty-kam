<script lang="ts">
  import { getTrips, type TripsData } from '../lib/api';
  import { dayRange, duration } from '../lib/journal';
  import { presence } from '../lib/presence.svelte';
  import {
    WEEKDAYS, activeDays, binOf, formatHour, heatmap, hourSpan, maxCell, oneDecimal, outings,
    peakHour, perDay, type Kind,
  } from '../lib/stats';

  const RANGES = [7, 30, 90] as const;
  const REFRESH_MS = 60_000;
  const MIN_FOR_PEAK = 3; // a "busiest time" needs a few trips behind it

  let days = $state<number>(30);
  let cat = $state<string | null>(null);
  let kind = $state<Kind>('left');
  let asTable = $state(false);
  let data = $state<TripsData | null>(null);
  let loading = $state(false);
  let failed = $state(false);
  let picked = $state<{ row: number; hour: number } | null>(null);
  let pickedDay = $state<number | null>(null);
  let gridEl: HTMLElement | undefined = $state();
  let scrollEl: HTMLElement | undefined = $state();

  async function load() {
    const mine = days;
    const now = new Date();
    loading = true;
    try {
      const result = await getTrips(dayRange(mine - 1, now).start, dayRange(0, now).end);
      if (mine === days) data = result; // ignore a slow answer for a range we've left
      failed = false;
    } catch {
      failed = true;
    } finally {
      loading = false;
    }
  }

  // Reload when the range changes, and keep it fresh. The old picture stays up meanwhile.
  $effect(() => {
    void days;
    void load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  });

  const catNames = $derived(
    presence.cats.length ? presence.cats.map((p) => p.cat) : [...new Set((data?.trips ?? []).map((t) => t.cat))],
  );
  const trips = $derived((data?.trips ?? []).filter((t) => !cat || t.cat === cat));
  const now = $derived(presence.now);
  const subject = $derived(cat ?? 'the cats');

  const grid = $derived(heatmap(trips, kind));
  const top = $derived(maxCell(grid));
  const bars = $derived(perDay(trips, 'left', days, now));
  const barMax = $derived(Math.max(1, ...bars.map((b) => b.count)));

  const rangeStart = $derived(dayRange(days - 1, now).start);
  const span = $derived(activeDays(rangeStart, data?.first_at ? new Date(data.first_at) : null, now));
  const departures = $derived(trips.filter((t) => t.kind === 'left').length);
  // Averages are per cat, so "Both" isn't just the two cats added together.
  const perCat = $derived(cat ? 1 : Math.max(1, catNames.length));
  const done = $derived(outings(trips));
  const longest = $derived(done.reduce<(typeof done)[number] | null>((a, o) => (!a || o.seconds > a.seconds ? o : a), null));
  const goesOut = $derived(peakHour(heatmap(trips, 'left')));
  const comesHome = $derived(peakHour(heatmap(trips, 'arrived')));

  const verb = $derived(kind === 'left' ? 'went outside' : 'came home');
  const heading = $derived(
    kind === 'left' ? `When ${subject === 'the cats' ? 'they go' : `${subject} goes`} outside`
                    : `When ${subject === 'the cats' ? 'they come' : `${subject} comes`} home`,
  );
  const times = (n: number) => `${n} ${n === 1 ? 'time' : 'times'}`;

  const readout = $derived(
    picked
      ? `${WEEKDAYS[picked.row]}s, ${hourSpan(picked.hour)}: ${subject} ${verb} ${times(grid[picked.row][picked.hour])}`
      : 'Tap a square for details.',
  );
  const barReadout = $derived(
    pickedDay === null
      ? 'Tap a bar for details.'
      : `${bars[pickedDay].day.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}: ` +
        `${bars[pickedDay].count} ${bars[pickedDay].count === 1 ? 'trip' : 'trips'}` +
        (pickedDay === bars.length - 1 ? ' so far' : ''),
  );

  // Table twin of the heatmap: only the busy slots, busiest first.
  const slots = $derived(
    grid
      .flatMap((row, r) => row.map((count, hour) => ({ row: r, hour, count })))
      .filter((s) => s.count > 0)
      .sort((a, b) => b.count - a.count || a.row - b.row || a.hour - b.hour),
  );

  function move(event: KeyboardEvent) {
    const steps: Record<string, [number, number]> = {
      ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1],
    };
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    const from = picked ?? { row: 0, hour: 0 };
    const next = {
      row: Math.min(6, Math.max(0, from.row + step[0])),
      hour: Math.min(23, Math.max(0, from.hour + step[1])),
    };
    picked = next;
    gridEl?.querySelector<HTMLElement>(`[data-r="${next.row}"][data-h="${next.hour}"]`)?.focus();
  }

  // On a narrow screen the heatmap scrolls sideways; start it at the first busy hour, not midnight.
  $effect(() => {
    void asTable;
    const first = grid.flat().length ? Math.min(...grid.flatMap((row) => row.map((n, h) => (n > 0 ? h : 24)))) : 24;
    if (!scrollEl || first >= 24 || scrollEl.scrollWidth <= scrollEl.clientWidth) return;
    const column = (scrollEl.scrollWidth - 48) / 24; // 3rem of day labels, then 24 columns
    scrollEl.scrollLeft = Math.max(0, (first - 0.5) * column);
  });

  const hourLabel = (h: number) => formatHour(h).replace(' AM', 'a').replace(' PM', 'p');
  const barLabel = (d: Date) => d.toLocaleDateString([], { month: 'short', day: 'numeric' });
</script>

<section class="stats" class:loading>
  <div class="filters" role="group" aria-label="Filters">
    <div class="seg" role="group" aria-label="Time range">
      {#each RANGES as r (r)}
        <button aria-pressed={days === r} class:on={days === r} onclick={() => { days = r; picked = null; pickedDay = null; }}>{r} days</button>
      {/each}
    </div>
    <div class="seg" role="group" aria-label="Cat">
      <button aria-pressed={cat === null} class:on={cat === null} onclick={() => (cat = null)}>Both</button>
      {#each catNames as name (name)}
        <button aria-pressed={cat === name} class:on={cat === name} onclick={() => (cat = name)}>{name}</button>
      {/each}
    </div>
    <div class="seg" role="group" aria-label="What to show">
      <button aria-pressed={kind === 'left'} class:on={kind === 'left'} onclick={() => { kind = 'left'; picked = null; }}>Going out</button>
      <button aria-pressed={kind === 'arrived'} class:on={kind === 'arrived'} onclick={() => { kind = 'arrived'; picked = null; }}>Coming home</button>
    </div>
    <button class="table-toggle" aria-pressed={asTable} class:on={asTable} onclick={() => (asTable = !asTable)}>Table view</button>
  </div>

  {#if data && trips.length === 0}
    <p class="empty">No trips recorded yet. This fills in as {subject} come{subject === 'the cats' ? '' : 's'} and go{subject === 'the cats' ? '' : 'es'}.</p>
  {:else if data}
    <div class="tiles">
      <div class="tile"><span class="label">Trips outside per day</span><span class="value">{oneDecimal(departures / span / perCat)}</span>{#if perCat > 1}<span class="sub">average per cat</span>{/if}</div>
      <div class="tile"><span class="label">Time outside per day</span><span class="value">{done.length ? duration(done.reduce((a, o) => a + o.seconds, 0) / span / perCat) : '—'}</span></div>
      <div class="tile"><span class="label">Busiest time to go out</span><span class="value">{goesOut && goesOut.count >= MIN_FOR_PEAK ? `around ${formatHour(goesOut.hour)}` : '—'}</span></div>
      <div class="tile"><span class="label">Busiest time to come home</span><span class="value">{comesHome && comesHome.count >= MIN_FOR_PEAK ? `around ${formatHour(comesHome.hour)}` : '—'}</span></div>
      <div class="tile"><span class="label">Longest outing</span><span class="value">{longest ? duration(longest.seconds) : '—'}</span>{#if longest}<span class="sub">{cat ? '' : `${longest.cat}, `}{longest.start.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}</span>{/if}</div>
    </div>

    <div class="card">
      <h2>{heading}</h2>
      {#if asTable}
        <div class="tablewrap">
          <table>
            <caption>Busiest times, most {verb} first</caption>
            <thead><tr><th>Day</th><th>Time</th><th>Times</th></tr></thead>
            <tbody>
              {#each slots as s (`${s.row}-${s.hour}`)}
                <tr><td>{WEEKDAYS[s.row]}</td><td>{hourSpan(s.hour)}</td><td>{s.count}</td></tr>
              {/each}
            </tbody>
          </table>
        </div>
      {:else}
        <div class="scroll" bind:this={scrollEl}>
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
          <div class="heat" bind:this={gridEl} role="grid" aria-label={heading} tabindex="-1" onkeydown={move}>
            <div class="corner"></div>
            {#each Array.from({ length: 24 }, (_, h) => h) as h (h)}
              <div class="hour">{h % 3 === 0 ? hourLabel(h) : ''}</div>
            {/each}
            {#each WEEKDAYS as day, r (day)}
              <div class="day">{day.slice(0, 3)}</div>
              {#each grid[r] as count, h (h)}
                {@const on = picked?.row === r && picked?.hour === h}
                <button
                  class="cell" class:on data-bin={binOf(count, top)} data-r={r} data-h={h}
                  tabindex={on || (!picked && r === 0 && h === 0) ? 0 : -1}
                  aria-label={`${day}s, ${hourSpan(h)}: ${times(count)}`}
                  onpointerenter={(e) => e.pointerType === 'mouse' && (picked = { row: r, hour: h })}
                  onfocus={() => (picked = { row: r, hour: h })}
                  onclick={() => (picked = { row: r, hour: h })}
                ></button>
              {/each}
            {/each}
          </div>
        </div>
        <div class="foot">
          <p class="readout" aria-live="polite">{readout}</p>
          <div class="legend" aria-hidden="true">
            <span>none</span><i data-bin="0"></i>
            <span>1</span><i data-bin="1"></i><i data-bin="2"></i><i data-bin="3"></i><i data-bin="4"></i><i data-bin="5"></i><span>{top}</span>
          </div>
        </div>
      {/if}
    </div>

    <div class="card">
      <h2>Trips outside per day</h2>
      {#if asTable}
        <div class="tablewrap">
          <table>
            <caption>Departures per day, newest first</caption>
            <thead><tr><th>Day</th><th>Trips</th></tr></thead>
            <tbody>
              {#each [...bars].reverse() as b (b.day.getTime())}
                <tr><td>{b.day.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}</td><td>{b.count}</td></tr>
              {/each}
            </tbody>
          </table>
        </div>
      {:else}
        <div class="chart">
          <div class="yaxis" aria-hidden="true"><span>{barMax}</span><span>0</span></div>
          <div class="plot">
            {#each bars as b, i (b.day.getTime())}
              <button
                class="slot" class:on={pickedDay === i}
                aria-label={`${barLabel(b.day)}: ${b.count} ${b.count === 1 ? 'trip' : 'trips'}`}
                onpointerenter={(e) => e.pointerType === 'mouse' && (pickedDay = i)}
                onfocus={() => (pickedDay = i)}
                onclick={() => (pickedDay = i)}
              >
                <span class="bar" style:height={`${(b.count / barMax) * 100}%`}></span>
              </button>
            {/each}
          </div>
          <div class="xaxis" aria-hidden="true">
            <span>{barLabel(bars[0].day)}</span><span>{barLabel(bars[bars.length - 1].day)}</span>
          </div>
        </div>
        <p class="readout" aria-live="polite">{barReadout}</p>
      {/if}
    </div>
  {/if}

  {#if failed}<p class="offline">Can't reach the server. Showing the last update.</p>{/if}
</section>

<style>
  .stats {
    /* Sequential ramp: five blue steps that stay visible on the dark card, brighter = more. */
    --bin1: #1757ac; --bin2: #2370cd; --bin3: #338ced; --bin4: #6aabf1; --bin5: #9dc8f7;
    --empty: #1f2636;
    --bar: #338ced;
    --grid: #303a50;
    height: 100%; display: flex; flex-direction: column; gap: 14px; overflow-y: auto; padding-bottom: 8px;
    transition: opacity 0.2s;
  }
  .stats.loading { opacity: 0.7; } /* keep the picture while reloading; no skeleton flash */

  .filters { display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; }
  .seg { display: flex; gap: 4px; padding: 4px; border-radius: 999px; background: var(--surface); }
  .seg button, .table-toggle {
    min-height: 44px; padding: 0 18px; border: 0; border-radius: 999px; cursor: pointer;
    background: transparent; color: var(--muted); font-size: 1rem; font-weight: 600;
  }
  .seg button.on { background: var(--surface-2); color: var(--text); box-shadow: inset 0 0 0 2px var(--accent); }
  .table-toggle { margin-left: auto; background: var(--surface); }
  .table-toggle.on { color: var(--text); box-shadow: inset 0 0 0 2px var(--accent); }

  .tiles { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
  .tile { display: flex; flex-direction: column; gap: 4px; padding: 14px 16px; border-radius: var(--radius); background: var(--surface); }
  .label { color: var(--muted); font-size: 0.9rem; }
  .value { font-size: clamp(1.4rem, 3.4vmin, 2rem); font-weight: 600; }
  .sub { color: var(--muted); font-size: 0.85rem; }

  .card { padding: 16px 18px; border-radius: var(--radius); background: var(--surface); }
  h2 { margin: 0 0 12px; font-size: 1.15rem; font-weight: 600; }

  .scroll { overflow-x: auto; }
  .heat {
    display: grid; grid-template-columns: 3rem repeat(24, minmax(24px, 1fr)); gap: 2px; min-width: 640px;
  }
  .hour { font-size: 0.75rem; color: var(--muted); white-space: nowrap; overflow: visible; }
  /* Pinned, so the weekday names stay put while the hours scroll sideways on a phone. */
  .day, .corner { position: sticky; left: 0; z-index: 1; background: var(--surface); }
  .day { display: grid; align-items: center; font-size: 0.85rem; color: var(--muted); }
  .cell {
    height: 30px; padding: 0; border: 0; border-radius: 4px; cursor: pointer; background: var(--empty);
  }
  [data-bin='1'] { background: var(--bin1); }
  [data-bin='2'] { background: var(--bin2); }
  [data-bin='3'] { background: var(--bin3); }
  [data-bin='4'] { background: var(--bin4); }
  [data-bin='5'] { background: var(--bin5); }
  .cell.on, .cell:focus-visible { outline: 2px solid var(--text); outline-offset: 1px; }

  .foot { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 24px; margin-top: 10px; }
  .readout { margin: 0; min-height: 1.5em; color: var(--text); }
  .legend { display: flex; align-items: center; gap: 4px; color: var(--muted); font-size: 0.8rem; }
  .legend i { width: 22px; height: 12px; border-radius: 3px; background: var(--empty); }
  .legend i[data-bin='1'] { background: var(--bin1); }
  .legend i[data-bin='2'] { background: var(--bin2); }
  .legend i[data-bin='3'] { background: var(--bin3); }
  .legend i[data-bin='4'] { background: var(--bin4); }
  .legend i[data-bin='5'] { background: var(--bin5); }
  .legend span { padding: 0 4px; }

  .chart { display: grid; grid-template-columns: 2.2rem 1fr; grid-template-rows: 130px auto; gap: 4px 8px; }
  .yaxis { display: flex; flex-direction: column; justify-content: space-between; text-align: right; font-size: 0.75rem; color: var(--muted); }
  .plot {
    display: flex; align-items: stretch; border-bottom: 1px solid var(--grid);
    background: linear-gradient(var(--grid), var(--grid)) top / 100% 1px no-repeat; /* the one gridline, at the top value */
  }
  .slot { flex: 1; min-width: 0; padding: 0; border: 0; background: transparent; display: flex; align-items: flex-end; justify-content: center; cursor: pointer; }
  .bar { width: min(24px, calc(100% - 2px)); background: var(--bar); border-radius: 4px 4px 0 0; min-height: 0; }
  .slot.on .bar, .slot:focus-visible .bar { background: var(--bin5); }
  .slot:focus-visible { outline: 2px solid var(--text); outline-offset: -2px; border-radius: 4px; }
  .xaxis { grid-column: 2; display: flex; justify-content: space-between; font-size: 0.75rem; color: var(--muted); }

  .tablewrap { max-height: 320px; overflow-y: auto; }
  table { width: 100%; border-collapse: collapse; }
  caption { text-align: left; color: var(--muted); padding-bottom: 6px; font-size: 0.9rem; }
  th, td { text-align: left; padding: 8px 6px; border-bottom: 1px solid var(--surface-2); }
  th { color: var(--muted); font-weight: 600; }

  .empty, .offline { margin: 24px 0; text-align: center; color: var(--muted); font-size: 1.1rem; }
  .offline { color: var(--accent); font-size: 0.9rem; margin: 0; }

  @media (max-width: 720px), (orientation: portrait) {
    .tiles { grid-template-columns: 1fr 1fr; }
    .tile:last-child { grid-column: 1 / -1; }
    .table-toggle { margin-left: 0; }
  }
</style>
