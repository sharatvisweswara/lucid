import { spawn } from "node:child_process";
import fs from "node:fs";
import { mkdir, rm } from "node:fs/promises";
import net from "node:net";
import path from "node:path";
import process from "node:process";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const rootDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const webDir = path.join(rootDir, "web");
const artifactsDir = path.resolve(process.env.E2E_ARTIFACTS_DIR || path.join(rootDir, ".e2e-artifacts", "e2e"));
const screenshotDir = path.join(artifactsDir, "screenshots");
const logDir = path.join(artifactsDir, "logs");
const uploadFixturePath = path.join(rootDir, "scripts", "e2e", "fixtures", "Apollo Project Checklist.txt");
const defaultDatabaseUrl = "postgresql+psycopg://lucid:lucid@127.0.0.1:19432/lucid_e2e";
const databaseUrl = process.env.E2E_DATABASE_URL || defaultDatabaseUrl;
const usesExistingPostgres = Boolean(process.env.E2E_DATABASE_URL);
const e2eEncryptionKey = Buffer.alloc(32, 0x42).toString("base64");

const childProcesses = [];

async function ensureCleanArtifacts() {
  const relative = path.relative(rootDir, artifactsDir);
  const allowedRoot = relative.startsWith(`.e2e-artifacts${path.sep}`) ||
    relative.startsWith(`${path.join("local", "project-transition")}${path.sep}`);
  if (!allowedRoot || !/^e2e(?:-[a-z0-9_-]+)?$/.test(path.basename(artifactsDir))) {
    throw new Error("E2E_ARTIFACTS_DIR must be a dedicated e2e directory under .e2e-artifacts or local/project-transition.");
  }
  await rm(artifactsDir, { recursive: true, force: true });
  await mkdir(screenshotDir, { recursive: true });
  await mkdir(logDir, { recursive: true });
}

async function freePort() {
  return await new Promise((resolve, reject) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => {
        if (typeof address === "object" && address) {
          resolve(address.port);
        } else {
          reject(new Error("Failed to allocate a free port."));
        }
      });
    });
    server.on("error", reject);
  });
}

function createLogStream(name) {
  return fs.createWriteStream(path.join(logDir, `${name}.log`), { flags: "a" });
}

function writeBanner(message) {
  console.log(`[e2e] ${message}`);
}

function tailLogFile(name, lines = 40) {
  const logPath = path.join(logDir, `${name}.log`);
  if (!fs.existsSync(logPath)) return "";
  const content = fs.readFileSync(logPath, "utf8").trim().split("\n");
  return content.slice(-lines).join("\n");
}

function startProcess(name, command, args, { cwd = rootDir, env = {} } = {}) {
  const logStream = createLogStream(name);
  const child = spawn(command, args, {
    cwd,
    env: { ...process.env, ...env },
    detached: process.platform !== "win32",
    stdio: ["ignore", "pipe", "pipe"],
  });

  childProcesses.push({ name, child });

  for (const stream of [child.stdout, child.stderr]) {
    stream?.on("data", (chunk) => {
      logStream.write(chunk);
    });
  }

  child.on("exit", (code, signal) => {
    logStream.write(`\n[process-exit] code=${code} signal=${signal}\n`);
    logStream.end();
  });

  return child;
}

async function runCommand(name, command, args, options = {}) {
  const child = startProcess(name, command, args, options);
  const exitCode = await new Promise((resolve, reject) => {
    child.on("error", reject);
    child.on("exit", (code) => resolve(code ?? 1));
  });
  if (exitCode !== 0) {
    throw new Error(`${name} failed.\n${tailLogFile(name)}`);
  }
}

async function waitForHttp(url, { timeoutMs = 60000 } = {}) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) return;
    } catch {
      // Keep polling until timeout.
    }
    await delay(500);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function terminateChildren() {
  const shutdownOrder = [...childProcesses].reverse();

  for (const { child } of shutdownOrder) {
    if (child.exitCode !== null) continue;
    if (process.platform !== "win32") {
      try {
        process.kill(-child.pid, "SIGTERM");
      } catch {
        child.kill("SIGTERM");
      }
    } else {
      child.kill("SIGTERM");
    }
  }

  await delay(1500);

  for (const { child } of shutdownOrder) {
    if (child.exitCode !== null) continue;
    if (process.platform !== "win32") {
      try {
        process.kill(-child.pid, "SIGKILL");
      } catch {
        child.kill("SIGKILL");
      }
    } else {
      child.kill("SIGKILL");
    }
  }
}

async function main() {
  await ensureCleanArtifacts();

  const fakePort = await freePort();
  const fixturePort = await freePort();
  const apiPort = await freePort();
  const webPort = await freePort();
  const fakeBaseUrl = `http://127.0.0.1:${fakePort}/v1`;
  const backendOrigin = `http://127.0.0.1:${apiPort}`;
  const webOrigin = `http://127.0.0.1:${webPort}`;
  const fixtureUrl = `http://127.0.0.1:${fixturePort}/apollo-project.html`;
  const rssFixtureUrl = `http://127.0.0.1:${fixturePort}/apollo-stream.xml`;

  const sharedEnv = {
    // This harness supplies every setting itself; never open checkout .env.
    LUCID_ENV_FILE: process.platform === "win32" ? "NUL" : "/dev/null",
    DATABASE_URL: databaseUrl,
    EMBEDDING_BASE_URL: fakeBaseUrl,
    EMBEDDING_API_KEY: "e2e",
    EMBEDDING_MODEL: "lucid-e2e-embed",
    EMBEDDING_DIMENSIONS: "768",
    LLM_PROVIDER: "ollama",
    LLM_OLLAMA_BASE_URL: fakeBaseUrl,
    LLM_OLLAMA_API_KEY: "e2e",
    LLM_OLLAMA_MODEL: "lucid-e2e-chat",
    // Required for the real email setup form. Generate a deterministic test-only
    // Fernet key at runtime so the harness contains no credential-shaped literal.
    LUCID_ENCRYPTION_KEY: e2eEncryptionKey,
    LUCID_LOG_LEVEL: "INFO",
    LUCID_E2E_ALLOW_PRIVATE_URLS: "1",
  };

  try {
    if (usesExistingPostgres) {
      writeBanner("Using configured Postgres for lucid_e2e.");
    } else {
      writeBanner("Starting Docker Postgres.");
      await runCommand("docker-postgres", "docker", ["compose", "up", "-d", "postgres"]);
    }

    writeBanner("Resetting lucid_e2e.");
    await runCommand("reset-db", "uv", ["run", "python", "scripts/e2e/reset_db.py", "reset"], {
      env: sharedEnv,
    });

    writeBanner("Running migrations.");
    await runCommand("migrate-db", "uv", ["run", "lucid-migrate"], { env: sharedEnv });

    writeBanner("Seeding inbox and quarantine coverage.");
    await runCommand("seed-db", "uv", ["run", "python", "scripts/e2e/reset_db.py", "seed"], {
      env: sharedEnv,
    });

    writeBanner("Starting deterministic support services.");
    startProcess("fake-openai", "node", ["scripts/e2e/fake_openai_server.mjs"], {
      env: { ...sharedEnv, E2E_FAKE_OPENAI_PORT: String(fakePort) },
    });
    await waitForHttp(`http://127.0.0.1:${fakePort}/health`);

    startProcess("fixture-server", "node", ["scripts/e2e/fixture_server.mjs"], {
      env: { E2E_FIXTURE_PORT: String(fixturePort) },
    });
    await waitForHttp(`http://127.0.0.1:${fixturePort}/health`);

    writeBanner("Starting API and worker.");
    startProcess(
      "api",
      "uv",
      ["run", "uvicorn", "scripts.e2e.api_fixture:app", "--host", "127.0.0.1", "--port", String(apiPort)],
      { env: sharedEnv },
    );
    await waitForHttp(`${backendOrigin}/api/bootstrap`);

    startProcess("worker", "uv", ["run", "python", "-m", "scripts.e2e.api_fixture"], { env: sharedEnv });
    await delay(1500);

    writeBanner("Starting Vite.");
    startProcess("vite", "npm", ["run", "dev", "--", "--host", "127.0.0.1", "--port", String(webPort)], {
      cwd: webDir,
    });
    await waitForHttp(webOrigin);

    writeBanner("Running Playwright.");
    await runCommand("playwright", "npm", ["run", "test:e2e"], {
      cwd: webDir,
      env: {
        CI: "1",
        PLAYWRIGHT_BASE_URL: webOrigin,
        E2E_BACKEND_ORIGIN: backendOrigin,
        E2E_FIXTURE_URL: fixtureUrl,
        E2E_RSS_FIXTURE_URL: rssFixtureUrl,
        E2E_UPLOAD_FILE: uploadFixturePath,
        E2E_SCREENSHOT_DIR: screenshotDir,
      },
    });

    writeBanner(`Complete. Screenshots: ${screenshotDir}`);
  } finally {
    await terminateChildren();
  }
}

main().catch((error) => {
  console.error(`[e2e] ${error instanceof Error ? error.message : String(error)}`);
  process.exitCode = 1;
});
