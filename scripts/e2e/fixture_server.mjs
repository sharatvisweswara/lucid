import { readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const fixtureDir = path.join(__dirname, "fixtures");
const port = Number(process.env.E2E_FIXTURE_PORT || 0);

const CONTENT_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".md": "text/markdown; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".xml": "application/rss+xml; charset=utf-8",
};

function contentTypeFor(filePath) {
  return CONTENT_TYPES[path.extname(filePath)] ?? "application/octet-stream";
}

const server = http.createServer(async (req, res) => {
  try {
    if (req.method === "GET" && req.url === "/health") {
      res.writeHead(200, { "content-type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ ok: true }));
      return;
    }

    const url = new URL(req.url ?? "/", "http://127.0.0.1");
    const requestedPath = url.pathname === "/" ? "apollo-project.html" : url.pathname.replace(/^\/+/, "");
    const diskPath = path.normalize(path.join(fixtureDir, requestedPath));

    if (!diskPath.startsWith(fixtureDir)) {
      res.writeHead(403);
      res.end("forbidden");
      return;
    }

    const content = await readFile(diskPath);
    res.writeHead(200, { "content-type": contentTypeFor(diskPath) });
    res.end(content);
  } catch (error) {
    res.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
    res.end(error instanceof Error ? error.message : "not found");
  }
});

server.listen(port, "127.0.0.1", () => {
  const address = server.address();
  if (typeof address === "object" && address) {
    console.log(`fixture-server listening on http://127.0.0.1:${address.port}`);
  }
});
