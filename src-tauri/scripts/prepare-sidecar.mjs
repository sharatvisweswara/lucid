import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const scriptDir = dirname(fileURLToPath(import.meta.url));
const tauriDir = resolve(scriptDir, "..");
const sidecarDir = resolve(tauriDir, "sidecars", "hermione-backend");
const binariesDir = resolve(tauriDir, "binaries");

const extension = process.platform === "win32" ? ".exe" : "";
const targetTriple = execFileSync("rustc", ["--print", "host-tuple"], {
  encoding: "utf8",
}).trim();

execFileSync("cargo", ["build"], {
  cwd: sidecarDir,
  stdio: "inherit",
});

mkdirSync(binariesDir, { recursive: true });

const source = resolve(sidecarDir, "target", "debug", `hermione-backend${extension}`);
const target = resolve(binariesDir, `hermione-backend-${targetTriple}${extension}`);
copyFileSync(source, target);
console.log(`Prepared ${target}`);
