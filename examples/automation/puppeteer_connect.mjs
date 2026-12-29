#!/usr/bin/env node
/**
 * Minimal Puppeteer Core (Node.js) CDP connection example for Lensku Browser.
 *
 * Install puppeteer-core separately:
 *   npm install puppeteer-core
 *
 * Usage:
 *   python3 lensku_browser.py create bot_us --preset win-nvidia-rtx3060
 *   python3 lensku_browser.py launch bot_us --debug-port 9222
 *   node examples/automation/puppeteer_connect.mjs http://127.0.0.1:9222
 *   python3 lensku_browser.py stop bot_us
 */
import puppeteer from "puppeteer-core";

const browserURL = process.argv[2] || "http://127.0.0.1:9222";
const targetURL = process.argv[3] || "";

const browser = await puppeteer.connect({ browserURL, defaultViewport: null });
try {
  const pages = await browser.pages();
  const page = pages[0] || (await browser.newPage());
  if (targetURL) {
    await page.goto(targetURL, { waitUntil: "domcontentloaded" });
  }
  const info = await page.evaluate(() => ({
    userAgent: navigator.userAgent,
    platform: navigator.platform,
    hardwareConcurrency: navigator.hardwareConcurrency,
    webdriver: navigator.webdriver,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  }));
  console.log(JSON.stringify(info, null, 2));
} finally {
  browser.disconnect();
}
