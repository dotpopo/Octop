import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Vite's emptyOutDir silently skips files the running server still holds open,
// so repeated builds leave every past bundle on disk. Moving the directory
// aside first always succeeds; the old copy is removed on the next run.
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outDir = path.resolve(root, "../src/octop/dashboard");
const prevDir = path.resolve(root, "../src/octop/.dashboard-prev");

if (fs.existsSync(prevDir)) {
  try {
    fs.rmSync(prevDir, { recursive: true, force: true });
  } catch {
    // A locked file keeps the copy around; harmless, retried next build.
  }
}

if (fs.existsSync(outDir)) {
  try {
    fs.renameSync(outDir, prevDir);
    console.log("[build] previous output moved aside");
  } catch (error) {
    console.warn(`[build] could not move previous output: ${error.message}`);
  }
}
