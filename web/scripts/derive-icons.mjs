#!/usr/bin/env node
/**
 * Derive every app icon from assets/lucid-icon-master.svg.
 *
 * Requires Node and ImageMagick 7 (`magick`), including its built-in MSVG renderer. No
 * prepared PNG, Python/Pillow, platform SDK, or local review artifact is an input.
 * SVGs are supersampled at 4x before Lanczos reduction. PNG metadata is stripped;
 * ICO/ICNS containers are written here so their frame sets are explicit and stable.
 * Pin ImageMagick's version when byte-for-byte output across machines is required.
 */

import { execFile as execFileCb } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFile = promisify(execFileCb);
const webDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const iconsDir = resolve(webDir, "../src-tauri/icons");
const masterSvg = resolve(webDir, "assets/lucid-icon-master.svg");
const icoSizes = [16, 24, 32, 48, 64, 128, 256];
// PNG-compatible standard/Retina slots; 16/32px use native ARGB resources below.
// PNG payloads in icp4/icp5/icp6 decode as colored noise in Apple's native decoder.
const icnsSlots = [
  ["ic07", 128],
  ["ic08", 256], ["ic09", 512], ["ic10", 1024], ["ic11", 32],
  ["ic12", 64], ["ic13", 256], ["ic14", 512],
];

async function writeIfChanged(path, value) {
  const next = Buffer.isBuffer(value) ? value : Buffer.from(value);
  try {
    if ((await readFile(path)).equals(next)) return;
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
  await mkdir(dirname(path), { recursive: true });
  await writeFile(path, next);
}

function checkPng(bytes, width, height, opaque) {
  if (!bytes.subarray(0, 8).equals(Buffer.from("89504e470d0a1a0a", "hex")) ||
      bytes.readUInt32BE(16) !== width || bytes.readUInt32BE(20) !== height ||
      bytes[24] !== 8 || bytes[25] !== (opaque ? 2 : 6)) {
    throw new Error(`Expected ${width}x${height} 8-bit ${opaque ? "RGB" : "RGBA"} PNG`);
  }
}

function icnsChunk(type, bytes) {
  const header = Buffer.alloc(8);
  header.write(type, 0, 4, "ascii");
  header.writeUInt32BE(bytes.length + 8, 4);
  return Buffer.concat([header, bytes]);
}

// ICNS ARGB planes use a PackBits-like stream: 0..127 means 1..128 literal
// bytes; 128..255 means repeat the following byte 3..130 times.
function packChannel(bytes) {
  const packed = [];
  const runAt = (start) => {
    let end = start + 1;
    while (end < bytes.length && end - start < 130 && bytes[end] === bytes[start]) end++;
    return end - start;
  };
  let i = 0;
  while (i < bytes.length) {
    const run = runAt(i);
    if (run >= 3) {
      packed.push(run + 125, bytes[i]);
      i += run;
    } else {
      const start = i++;
      while (i < bytes.length && i - start < 128 && runAt(i) < 3) i++;
      packed.push(i - start - 1, ...bytes.subarray(start, i));
    }
  }
  return Buffer.from(packed);
}

async function main() {
  const source = await readFile(masterSvg, "utf8");
  // Platform framing edits the tile/wrapper only. Both approved paths remain verbatim.
  const tileGroup = /<g id="tile">[\s\S]*?<\/g>/;
  if (!source.includes('viewBox="0 0 1024 1024"') || !tileGroup.test(source) ||
      !source.includes('id="letter-l"') || !source.includes('id="focus-corner"') ||
      /<(?:image|text|script)\b/.test(source)) {
    throw new Error("Expected the font-free, editable Lucid master with named tile and mark groups");
  }
  // The vector also supplies the background color for platform masks and padding.
  const charcoal = source.match(tileGroup)[0].match(/fill="(#[\da-f]{6})"/i)?.[1];
  if (!charcoal) throw new Error("Expected a six-digit tile fill in the Lucid master");
  const wrap = (svg, transform) => svg.replace(
    /(<svg\b[^>]*>)([\s\S]*)(<\/svg>)/,
    `$1<g transform="${transform}">$2</g>$3`,
  );
  const variants = {
    rounded: source,
    square: source.replace(tileGroup, `<g id="tile"><rect width="1024" height="1024" fill="${charcoal}"/></g>`),
    round: source.replace(tileGroup, `<g id="tile"><circle cx="512" cy="512" r="512" fill="${charcoal}"/></g>`),
    // One 82% tile, with transparent exterior margins; never wrap it in another tile.
    mac: wrap(source, "translate(92.16 92.16) scale(0.82)"),
    // In a 108dp foreground, the entire mark fits the mandatory central 66dp circle.
    // The approved 54dp bounding square becomes 45.36dp (diagonal 64.15dp).
    foreground: wrap(source.replace(tileGroup, ""), "translate(81.92 81.92) scale(0.84)"),
  };

  const workDir = await mkdtemp(join(tmpdir(), "lucid-icons-"));
  const cache = new Map();
  const outputs = new Set();
  try {
    // These scratch raster intermediates are always rebuilt from the vector.
    for (const [kind, svg] of Object.entries(variants)) {
      const svgPath = join(workDir, `${kind}.svg`);
      await writeFile(svgPath, svg);
      await execFile("magick", [
        "-background", "none", "-density", "288", `MSVG:${svgPath}`,
        "-alpha", "on", "-depth", "8", "-strip", "-define", "png:exclude-chunks=all",
        `PNG32:${join(workDir, `${kind}.png`)}`,
      ]);
    }

    async function raster(kind, width, height = width) {
      const key = `${kind}-${width}-${height}`;
      if (!cache.has(key)) {
        const size = Math.min(width, height);
        const path = join(workDir, `${key}.png`);
        const opaque = kind === "square";
        const args = [join(workDir, `${kind}.png`), "-filter", "Lanczos", "-resize", `${size}x${size}`];
        if (width !== height) {
          // Rectangular Messages artwork is centered at its original aspect ratio.
          args.push("-background", charcoal, "-gravity", "center", "-extent", `${width}x${height}`);
        }
        args.push("-alpha", opaque ? "off" : "on", "-depth", "8", "-strip",
          "-define", "png:exclude-chunks=all", `${opaque ? "PNG24" : "PNG32"}:${path}`);
        await execFile("magick", args);
        const bytes = await readFile(path);
        checkPng(bytes, width, height, opaque);
        cache.set(key, bytes);
      }
      return cache.get(key);
    }

    async function png(path, kind, width, height = width) {
      if (outputs.has(path)) throw new Error(`Duplicate icon output: ${path}`);
      outputs.add(path);
      await writeIfChanged(path, await raster(kind, width, height));
    }

    await png(resolve(webDir, "assets/lucid-icon-master.png"), "rounded", 1024);
    await writeIfChanged(resolve(webDir, "public/favicon.svg"), source);
    await png(resolve(webDir, "public/favicon.png"), "rounded", 64);
    await png(resolve(webDir, "public/apple-touch-icon.png"), "square", 180);

    // Apple catalogs are size/slot manifests, never prepared-art inputs.
    for (const catalog of ["AppIcon.appiconset", "Messages Icon.stickersiconset"]) {
      const dir = join(iconsDir, "apple-devices", catalog);
      const path = join(dir, "Contents.json");
      const manifest = JSON.parse(await readFile(path, "utf8"));
      for (const entry of manifest.images) {
        if (!entry.filename || basename(entry.filename) !== entry.filename) {
          throw new Error(`Invalid asset filename in ${path}`);
        }
        const scale = Number((entry.scale ?? "1x").replace(/x$/, ""));
        const dimensions = entry.size.split("x").map((n) => Number(n) * scale);
        if (dimensions.length !== 2 || dimensions.some((n) => !Number.isInteger(n) || n <= 0)) {
          throw new Error(`Invalid asset size in ${path}: ${entry.size} @ ${entry.scale}`);
        }
        await png(join(dir, entry.filename), entry.idiom === "mac" ? "mac" : "square", ...dimensions);
      }
      manifest.info = { ...manifest.info, author: "lucid" };
      await writeIfChanged(path, JSON.stringify(manifest, null, 2) + "\n");
    }

    const legacyIos = [
      ["20x20@1x", 20], ["20x20@2x", 40], ["20x20@2x-1", 40], ["20x20@3x", 60],
      ["29x29@1x", 29], ["29x29@2x", 58], ["29x29@2x-1", 58], ["29x29@3x", 87],
      ["40x40@1x", 40], ["40x40@2x", 80], ["40x40@2x-1", 80], ["40x40@3x", 120],
      ["60x60@2x", 120], ["60x60@3x", 180], ["76x76@1x", 76], ["76x76@2x", 152],
      ["83.5x83.5@2x", 167], ["512@2x", 1024],
    ];
    for (const [slot, size] of legacyIos) {
      await png(join(iconsDir, "ios", `AppIcon-${slot}.png`), "square", size);
    }

    for (const [name, size] of [["32x32", 32], ["64x64", 64], ["128x128", 128], ["128x128@2x", 256], ["icon", 512]]) {
      await png(join(iconsDir, `${name}.png`), "mac", size);
    }
    for (const size of [30, 44, 71, 89, 107, 142, 150, 284, 310]) {
      await png(join(iconsDir, `Square${size}x${size}Logo.png`), "rounded", size);
    }
    await png(join(iconsDir, "StoreLogo.png"), "rounded", 50);

    for (const [density, scale] of [["mdpi", 1], ["hdpi", 1.5], ["xhdpi", 2], ["xxhdpi", 3], ["xxxhdpi", 4]]) {
      const dir = join(iconsDir, "android", `mipmap-${density}`);
      await png(join(dir, "ic_launcher.png"), "rounded", 48 * scale);
      await png(join(dir, "ic_launcher_round.png"), "round", 48 * scale);
      await png(join(dir, "ic_launcher_foreground.png"), "foreground", 108 * scale);
    }
    await png(join(iconsDir, "android/playstore-icon.png"), "square", 512);
    await writeIfChanged(join(iconsDir, "android/drawable/ic_launcher_background.xml"),
      `<?xml version="1.0" encoding="utf-8"?>\n<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108">\n  <path android:fillColor="${charcoal}" android:pathData="M0,0h108v108h-108z"/>\n</vector>\n`);
    for (const name of ["ic_launcher", "ic_launcher_round"]) {
      await writeIfChanged(join(iconsDir, `android/mipmap-anydpi-v26/${name}.xml`),
        '<?xml version="1.0" encoding="utf-8"?>\n<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n    <background android:drawable="@drawable/ic_launcher_background"/>\n    <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n</adaptive-icon>\n');
    }

    // PNG frames in an explicit ICO directory (Windows Vista and later).
    const icoImages = [];
    const icoHeader = Buffer.alloc(6 + icoSizes.length * 16);
    icoHeader.writeUInt16LE(1, 2);
    icoHeader.writeUInt16LE(icoSizes.length, 4);
    let offset = icoHeader.length;
    for (const [i, size] of icoSizes.entries()) {
      const bytes = await raster("rounded", size);
      const entry = 6 + i * 16;
      icoHeader[entry] = size === 256 ? 0 : size;
      icoHeader[entry + 1] = size === 256 ? 0 : size;
      icoHeader.writeUInt16LE(1, entry + 4);
      icoHeader.writeUInt16LE(32, entry + 6);
      icoHeader.writeUInt32LE(bytes.length, entry + 8);
      icoHeader.writeUInt32LE(offset, entry + 12);
      offset += bytes.length;
      icoImages.push(bytes);
    }
    await writeIfChanged(join(iconsDir, "icon.ico"), Buffer.concat([icoHeader, ...icoImages]));

    const chunks = [];
    for (const [size, type] of [[16, "ic04"], [32, "ic05"]]) {
      await raster("mac", size);
      const { stdout: pixels } = await execFile("magick", [
        join(workDir, `mac-${size}-${size}.png`), "-depth", "8", "rgba:-",
      ], { encoding: "buffer" });
      const planes = [0, 1, 2, 3].map((channel) =>
        Buffer.from(Array.from({ length: size * size }, (_, i) => pixels[i * 4 + channel])));
      chunks.push(icnsChunk(type, Buffer.concat([
        Buffer.from("ARGB"), ...[planes[3], ...planes.slice(0, 3)].map(packChannel),
      ])));
    }
    for (const [type, size] of icnsSlots) chunks.push(icnsChunk(type, await raster("mac", size)));
    const toc = icnsChunk("TOC ", Buffer.concat(chunks.map((chunk) => chunk.subarray(0, 8))));
    const header = Buffer.alloc(8);
    header.write("icns", 0, 4, "ascii");
    header.writeUInt32BE(8 + toc.length + chunks.reduce((sum, chunk) => sum + chunk.length, 0), 4);
    await writeIfChanged(join(iconsDir, "icon.icns"), Buffer.concat([header, toc, ...chunks]));

    console.log(`[icons] Derived ${outputs.size} PNGs, favicon SVG, 5 platform manifests and ICO/ICNS from the Lucid vector.`);
  } finally {
    await rm(workDir, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error("[icons] Failed to derive icons:", error?.stack ?? error);
  process.exitCode = 1;
});
