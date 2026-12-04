export type ViewId = 'home' | 'who' | 'journal' | 'stats' | 'settings';

export const views: { id: ViewId; label: string; icon: string }[] = [
  { id: 'home', label: 'Live', icon: '📹' },
  { id: 'who', label: "Who's Home", icon: '🐾' },
  { id: 'journal', label: 'Journal', icon: '📓' },
  { id: 'stats', label: 'Stats', icon: '📊' },
  { id: 'settings', label: 'Settings', icon: '⚙️' },
];
