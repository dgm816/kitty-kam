import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

// In dev, forward API calls to the backend (uvicorn on :8000).
export default defineConfig({
  plugins: [svelte()],
  server: { proxy: { '/api': 'http://localhost:8000' } },
});
