#!/usr/bin/env node

import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

const DEFAULT_MAX_WAIT_MS = 90_000;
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

async function isReady(frame) {
  const app = frame.locator('[data-testid="stAppViewContainer"]').first();
  if (!(await app.isVisible().catch(() => false))) {
    return false;
  }

  const heading = app
    .getByRole("heading", { name: /^\s*NFL Matchup Board\s*$/i })
    .first();
  if (!(await heading.isVisible().catch(() => false))) {
    return false;
  }

  const seasonLabel = app.getByText(/^\s*Season\s*$/i).first();
  const weekLabel = app.getByText(/^\s*Week\s*$/i).first();
  return (
    (await seasonLabel.isVisible().catch(() => false)) &&
    (await weekLabel.isVisible().catch(() => false))
  );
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
        if (await isReady(frame)) {
          appFrame = frame;
          break;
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
      throw new Error("NFL Matchup Board app did not become ready within 90 seconds");
    }
    console.log(`Keep-warm visit reached ${appFrame.url() || url}`);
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
