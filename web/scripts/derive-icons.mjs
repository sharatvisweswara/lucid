#!/usr/bin/env node
/**
 * Sync app icons from prepared platform assets, deriving only fallback sizes.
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
const appleIconsetDir = resolve(tauriIconsDir, "apple-devices/AppIcon.appiconset");

const preparedCopies = new Map([
  [resolve(publicDir, "favicon.png"), resolve(appleIconsetDir, "icon-mac-32x32@2x.png")],
  [resolve(publicDir, "apple-touch-icon.png"), resolve(appleIconsetDir, "icon-ios-60x60@3x.png")],
]);

const preparedRoundedRgbaPngs = new Map([
  [resolve(tauriIconsDir, "icon.png"), resolve(appleIconsetDir, "icon-mac-512x512.png")],
  [resolve(tauriIconsDir, "32x32.png"), resolve(appleIconsetDir, "icon-mac-32x32.png")],
  [resolve(tauriIconsDir, "64x64.png"), resolve(appleIconsetDir, "icon-mac-32x32@2x.png")],
  [resolve(tauriIconsDir, "128x128.png"), resolve(appleIconsetDir, "icon-mac-128x128.png")],
  [resolve(tauriIconsDir, "128x128@2x.png"), resolve(appleIconsetDir, "icon-mac-128x128@2x.png")],
]);

const preparedRgbaPngs = new Map([
  [resolve(tauriIconsDir, "ios/AppIcon-20x20@2x.png"), resolve(appleIconsetDir, "icon-ios-20x20@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-20x20@2x-1.png"), resolve(appleIconsetDir, "icon-ios-20x20@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-20x20@3x.png"), resolve(appleIconsetDir, "icon-ios-20x20@3x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-29x29@2x.png"), resolve(appleIconsetDir, "icon-ios-29x29@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-29x29@2x-1.png"), resolve(appleIconsetDir, "icon-ios-29x29@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-29x29@3x.png"), resolve(appleIconsetDir, "icon-ios-29x29@3x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-40x40@2x.png"), resolve(appleIconsetDir, "icon-ios-40x40@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-40x40@2x-1.png"), resolve(appleIconsetDir, "icon-ios-40x40@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-40x40@3x.png"), resolve(appleIconsetDir, "icon-ios-40x40@3x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-60x60@2x.png"), resolve(appleIconsetDir, "icon-ios-60x60@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-60x60@3x.png"), resolve(appleIconsetDir, "icon-ios-60x60@3x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-76x76@2x.png"), resolve(appleIconsetDir, "icon-ios-76x76@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-83.5x83.5@2x.png"), resolve(appleIconsetDir, "icon-ios-83.5x83.5@2x.png")],
  [resolve(tauriIconsDir, "ios/AppIcon-512@2x.png"), resolve(appleIconsetDir, "icon-ios-1024x1024.png")],
]);

const fallbackPngSizes = new Map([
  [resolve(tauriIconsDir, "ios/AppIcon-20x20@1x.png"), 20],
  [resolve(tauriIconsDir, "ios/AppIcon-29x29@1x.png"), 29],
  [resolve(tauriIconsDir, "ios/AppIcon-40x40@1x.png"), 40],
  [resolve(tauriIconsDir, "ios/AppIcon-76x76@1x.png"), 76],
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
    "PNG32:" + tempPath,
  ]);
  return replaceIfChanged(tempPath, destPath);
}

async function convertToRgba(sourcePath, destPath, workDir) {
  const tempPath = join(workDir, tempNameFor(destPath));
  await ensureParentDir(tempPath);
  await execFile("magick", [
    sourcePath,
    "-alpha",
    "on",
    "-depth",
    "8",
    "-strip",
    "PNG32:" + tempPath,
  ]);
  return replaceIfChanged(tempPath, destPath);
}

async function writeRoundedRgba(sourcePath, destPath) {
  const { stdout } = await execFile("magick", [sourcePath, "-format", "%w", "info:"]);
  const size = Number.parseInt(stdout.trim(), 10);
  if (!Number.isFinite(size) || size <= 0) {
    throw new Error(`Could not determine image size for ${sourcePath}`);
  }

  const innerSize = Math.round(size * 0.82);
  const offset = Math.round((size - innerSize) / 2);
  const radius = Math.round(innerSize * 0.225);
  const strokeWidth = Math.max(1, Math.round(innerSize * 0.012));
  const strokeInset = Math.ceil(strokeWidth / 2);
  const roundedIconPath = destPath + ".rounded.png";
  await ensureParentDir(destPath);
  await execFile("magick", [
    sourcePath,
    "-resize",
    `${innerSize}x${innerSize}`,
    "-alpha",
    "set",
    "(",
    "-size",
    `${innerSize}x${innerSize}`,
    "xc:none",
    "-fill",
    "white",
    "-draw",
    `roundrectangle 0,0 ${innerSize - 1},${innerSize - 1} ${radius},${radius}`,
    ")",
    "-compose",
    "CopyOpacity",
    "-composite",
    "-stroke",
    "#5a564d",
    "-strokewidth",
    `${strokeWidth}`,
    "-fill",
    "none",
    "-draw",
    `roundrectangle ${strokeInset},${strokeInset} ${innerSize - 1 - strokeInset},${
      innerSize - 1 - strokeInset
    } ${radius},${radius}`,
    "-depth",
    "8",
    "-strip",
    "PNG32:" + roundedIconPath,
  ]);
  await execFile("magick", [
    "-size",
    `${size}x${size}`,
    "xc:none",
    roundedIconPath,
    "-geometry",
    `+${offset}+${offset}`,
    "-compose",
    "Over",
    "-composite",
    "-depth",
    "8",
    "-strip",
    "PNG32:" + destPath,
  ]);
}

async function convertToRoundedRgba(sourcePath, destPath, workDir) {
  const tempPath = join(workDir, tempNameFor(destPath));
  await writeRoundedRgba(sourcePath, tempPath);
  return replaceIfChanged(tempPath, destPath);
}

async function buildIcns(sourcePath, destPath, workDir) {
  const tempPng = join(workDir, "icon-1024.png");
  await writeRoundedRgba(sourcePath, tempPng);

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

    for (const [destPath, sourcePath] of preparedCopies) {
      await replaceIfChanged(sourcePath, destPath);
    }

    for (const [destPath, sourcePath] of preparedRoundedRgbaPngs) {
      await convertToRoundedRgba(sourcePath, destPath, workDir);
    }

    for (const [destPath, sourcePath] of preparedRgbaPngs) {
      await convertToRgba(sourcePath, destPath, workDir);
    }

    for (const [destPath, size] of fallbackPngSizes) {
      await rasterize(masterPng, destPath, size, workDir);
    }

    await execFile("magick", [
      "-background",
      "none",
      resolve(appleIconsetDir, "icon-mac-512x512@2x.png"),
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

    await buildIcns(
      resolve(appleIconsetDir, "icon-mac-512x512@2x.png"),
      resolve(tauriIconsDir, "icon.icns"),
      workDir,
    );

    console.log("[icons] Synced prepared app icons and derived fallback Tauri assets.");
  } finally {
    await rm(workDir, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error("[icons] Failed to derive icons:");
  console.error(error?.stack || error);
  process.exitCode = 1;
});
