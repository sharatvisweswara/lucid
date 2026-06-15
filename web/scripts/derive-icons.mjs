#!/usr/bin/env node
/**
 * Derive all favicon and Tauri icon artifacts from the master icon assets.
 */

import { execFile as execFileCb } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFile = promisify(execFileCb);

const scriptDir = dirname(fileURLToPath(import.meta.url));
const webDir = resolve(scriptDir, "..");
const repoDir = resolve(webDir, "..");
const masterSvg = resolve(webDir, "assets/hermione-icon-master.svg");
const masterPng = resolve(webDir, "assets/hermione-icon-master.png");
const publicDir = resolve(webDir, "public");
const tauriIconsDir = resolve(repoDir, "src-tauri/icons");

const pngSizes = new Map([
  [resolve(publicDir, "favicon.png"), 64],
  [resolve(publicDir, "apple-touch-icon.png"), 180],
  [resolve(tauriIconsDir, "icon.png"), 512],
  [resolve(tauriIconsDir, "32x32.png"), 32],
  [resolve(tauriIconsDir, "64x64.png"), 64],
  [resolve(tauriIconsDir, "128x128.png"), 128],
  [resolve(tauriIconsDir, "128x128@2x.png"), 256],
  [resolve(tauriIconsDir, "Square30x30Logo.png"), 30],
  [resolve(tauriIconsDir, "Square44x44Logo.png"), 44],
  [resolve(tauriIconsDir, "Square71x71Logo.png"), 71],
  [resolve(tauriIconsDir, "Square89x89Logo.png"), 89],
  [resolve(tauriIconsDir, "Square107x107Logo.png"), 107],
  [resolve(tauriIconsDir, "Square142x142Logo.png"), 142],
  [resolve(tauriIconsDir, "Square150x150Logo.png"), 150],
  [resolve(tauriIconsDir, "Square284x284Logo.png"), 284],
  [resolve(tauriIconsDir, "Square310x310Logo.png"), 310],
  [resolve(tauriIconsDir, "StoreLogo.png"), 50],
]);

function tempNameFor(destPath) {
  return relative(repoDir, destPath).replaceAll(/[\\/]/g, "__");
}

async function ensureParentDir(filePath) {
  await mkdir(dirname(filePath), { recursive: true });
}

async function replaceIfChanged(sourcePath, destPath) {
  const next = await readFile(sourcePath);
  let prev = null;
  try {
    prev = await readFile(destPath);
  } catch (error) {
    if (error?.code !== "ENOENT") {
      throw error;
    }
  }

  if (prev && Buffer.compare(prev, next) === 0) {
    return false;
  }

  await ensureParentDir(destPath);
  await writeFile(destPath, next);
  return true;
}

async function rasterize(masterPath, destPath, size, workDir) {
  const tempPath = join(workDir, tempNameFor(destPath));
  await ensureParentDir(tempPath);
  await execFile("magick", [
    "-background",
    "none",
    masterPath,
    "-density",
    "1024",
    "-resize",
    `${size}x${size}`,
    "-alpha",
    "on",
    "-depth",
    "8",
    "-strip",
    tempPath,
  ]);
  return replaceIfChanged(tempPath, destPath);
}

async function buildIcns(masterPath, destPath, workDir) {
  const tempPng = join(workDir, "icon-1024.png");
  await execFile("magick", [
    "-background",
    "none",
    masterPath,
    "-density",
    "1024",
    "-resize",
    "1024x1024",
    "-alpha",
    "on",
    "-depth",
    "8",
    "-strip",
    tempPng,
  ]);

  const tempIcns = join(workDir, "icon.icns");
  await execFile("python3", [
    "-c",
    "from PIL import Image; import sys; Image.open(sys.argv[1]).convert('RGBA').save(sys.argv[2])",
    tempPng,
    tempIcns,
  ]);
  return replaceIfChanged(tempIcns, destPath);
}

async function main() {
  const workDir = await mkdtemp(join(tmpdir(), "hermione-icons-"));
  try {
    await replaceIfChanged(masterSvg, resolve(publicDir, "favicon.svg"));

    for (const [destPath, size] of pngSizes) {
      await rasterize(masterPng, destPath, size, workDir);
    }

    await execFile("magick", [
      "-background",
      "none",
      masterPng,
      "-density",
      "1024",
      "-define",
      "icon:auto-resize=256,128,64,48,32,24,16",
      "-alpha",
      "on",
      "-depth",
      "8",
      "-strip",
      join(workDir, "icon.ico"),
    ]);
    await replaceIfChanged(join(workDir, "icon.ico"), resolve(tauriIconsDir, "icon.ico"));

    await buildIcns(masterPng, resolve(tauriIconsDir, "icon.icns"), workDir);

    console.log("[icons] Derived favicon and Tauri icon assets from hermione-icon-master assets.");
  } finally {
    await rm(workDir, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error("[icons] Failed to derive icons:");
  console.error(error?.stack || error);
  process.exitCode = 1;
});
