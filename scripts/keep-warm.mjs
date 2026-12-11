#!/usr/bin/env node

import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

const DEFAULT_MAX_WAIT_MS = 180_000;
const configuredWaitMs = Number(process.env.KEEP_WARM_TIMEOUT_MS);
const MAX_WAIT_MS =
  Number.isFinite(configuredWaitMs) && configuredWaitMs > 0
    ? Math.min(configuredWaitMs, DEFAULT_MAX_WAIT_MS)
    : DEFAULT_MAX_WAIT_MS;
const target = process.argv[2] || process.env.KEEP_WARM_URL || "https://nfl-board.streamlit.app/";
const WAKE_ACTION = /^\s*yes,\s*get\s*this\s*app\s*back\s*up!?\s*$/i;

function validateUrl(value) {
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error(`Invalid URL: ${value}`);
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error(`URL must use http or https: ${value}`);
  }
  return url.href;
}

function remainingMs(deadline) {
  return Math.max(0, deadline - Date.now());
}

async function appState(frame) {
  const app = frame.locator('[data-testid="stAppViewContainer"]').first();
  if (!(await app.isVisible().catch(() => false))) {
    return null;
  }

  const heading = app
    .getByRole("heading", { name: /^\s*NFL Matchup Board\s*$/i })
    .first();
  if (!(await heading.isVisible().catch(() => false))) {
    return null;
  }

  const seasonLabel = app.getByText(/^\s*Season\s*$/i).first();
  const weekLabel = app.getByText(/^\s*Week\s*$/i).first();
  if (
    !(await seasonLabel.isVisible().catch(() => false)) ||
    !(await weekLabel.isVisible().catch(() => false))
  ) {
    return null;
  }

  const status = frame.locator("[data-nfl-cache-status]").last();
  if ((await status.count().catch(() => 0)) === 0) {
    return { status: "missing", errors: [] };
  }
  const statusValue = await status.getAttribute("data-nfl-cache-status");
  const errorValue = await status.getAttribute("data-nfl-cache-errors");
  return {
    status: statusValue || "missing",
    errors: (errorValue || "")
      .split(",")
      .map((key) => key.trim())
      .filter(Boolean),
  };
}

function describeState(state) {
  if (!state) {
    return "app frame/header not detected";
  }
  const errors = state.errors.length > 0 ? `; feed keys: ${state.errors.join(", ")}` : "";
  return `cache status "${state.status}"${errors}`;
}

async function main() {
  const url = validateUrl(target);
  const deadline = Date.now() + MAX_WAIT_MS;
  let browser;
  try {
    // Keep the Playwright import after URL validation so malformed input fails
    // without loading the browser dependency.
    const { chromium } = require("playwright");
    browser = await chromium.launch({
      headless: true,
      timeout: Math.max(1, remainingMs(deadline)),
    });
    const context = await browser.newContext();
    const page = await context.newPage();
    page.setDefaultTimeout(Math.min(10_000, Math.max(1, remainingMs(deadline))));
    await page.goto(url, {
      waitUntil: "domcontentloaded",
      timeout: Math.max(1, remainingMs(deadline)),
    });

    let appFrame;
    let lastState;
    let wakeClicked = false;
    while (remainingMs(deadline) > 0) {
      for (const frame of page.frames()) {
        if (!wakeClicked) {
          const wakeButton = frame.getByRole("button", { name: WAKE_ACTION }).first();
          if (await wakeButton.isVisible().catch(() => false)) {
            try {
              await wakeButton.click({ timeout: Math.max(1, remainingMs(deadline)) });
              wakeClicked = true;
            } catch {
              // The wake page can be replaced while its action is clicked.
            }
          }
        }
        const state = await appState(frame);
        if (state) {
          lastState = state;
          if (state.status === "ready") {
            appFrame = frame;
            break;
          }
        }
      }
      if (appFrame) {
        break;
      }
      const waitMs = Math.min(500, remainingMs(deadline));
      if (waitMs > 0) {
        await page.waitForTimeout(waitMs);
      }
    }
    if (!appFrame) {
      throw new Error(
        `NFL Matchup Board tab data did not warm within ${MAX_WAIT_MS / 1000} seconds (${describeState(lastState)})`,
      );
    }
    console.log(`Keep-warm visit warmed all tab data at ${appFrame.url() || url}`);
  } finally {
    if (browser) {
      await browser.close().catch(() => {});
    }
  }
}

main().catch((error) => {
  console.error(`Keep-warm visit failed: ${error.message}`);
  process.exitCode = 1;
});
