import { defineConfig, devices } from "@playwright/test";

// Runs the real backend with the fake LLM, STT and Live providers (no API calls) and the
// built frontend.
const BACKEND_PORT = 8010;
const FRONTEND_PORT = 3010;

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  use: {
    baseURL: `http://127.0.0.1:${FRONTEND_PORT}`,
    trace: "off",
    permissions: ["microphone"],
    launchOptions: {
      args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
    },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `uv run uvicorn app.main:app --port ${BACKEND_PORT}`,
      cwd: "../backend",
      url: `http://127.0.0.1:${BACKEND_PORT}/api/health`,
      env: {
        LLM_PROVIDER: "fake",
        STT_PROVIDER: "fake",
        LIVE_PROVIDER: "fake",
        ALLOWED_ORIGINS: `["http://127.0.0.1:${FRONTEND_PORT}"]`,
        DATA_DIR: "./data/e2e",
      },
      reuseExistingServer: false,
    },
    {
      command: `npm run build && npx next start -p ${FRONTEND_PORT}`,
      url: `http://127.0.0.1:${FRONTEND_PORT}`,
      env: {
        BACKEND_URL: `http://127.0.0.1:${BACKEND_PORT}`,
        NEXT_PUBLIC_BACKEND_WS_URL: `ws://127.0.0.1:${BACKEND_PORT}`,
      },
      timeout: 180_000,
      reuseExistingServer: false,
    },
  ],
});
