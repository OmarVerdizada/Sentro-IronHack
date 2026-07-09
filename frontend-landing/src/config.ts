// URL of the DSPM console (FastAPI app). Override at build/dev time with
// VITE_APP_URL, e.g. VITE_APP_URL=https://console.sentro.io npm run build.
export const APP_URL = import.meta.env.VITE_APP_URL ?? 'http://localhost:8000'
