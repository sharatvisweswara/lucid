import { createHash } from "node:crypto";
import http from "node:http";

const port = Number(process.env.E2E_FAKE_OPENAI_PORT || 0);
const dimensions = Number(process.env.EMBEDDING_DIMENSIONS || 768);

const ENTITY_FIXTURES = [
  {
    name: "Apollo Project",
    type: "project",
    description: "A recurring project tracked across Lucid test fixtures.",
  },
  {
    name: "Lucid",
    type: "product",
    description: "The knowledge workbench used to organize the fixture corpus.",
  },
  {
    name: "Ada Lovelace",
    type: "person",
    description: "The reviewer named throughout the deterministic test fixtures.",
  },
];

function json(res, status, body) {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(payload),
  });
  res.end(payload);
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    let body = "";
    req.setEncoding("utf8");
    req.on("data", (chunk) => {
      body += chunk;
    });
    req.on("end", () => {
      try {
        resolve(body ? JSON.parse(body) : {});
      } catch (error) {
        reject(error);
      }
    });
    req.on("error", reject);
  });
}

function tokenize(text) {
  return String(text).toLowerCase().match(/[a-z0-9]+/g) ?? [];
}

function normalizeVector(vector) {
  const magnitude = Math.sqrt(vector.reduce((sum, value) => sum + value * value, 0));
  if (!magnitude) {
    vector[0] = 1;
    return vector;
  }
  return vector.map((value) => Number((value / magnitude).toFixed(8)));
}

function embedText(text) {
  const vector = new Array(dimensions).fill(0);
  const tokens = tokenize(text);

  if (tokens.length === 0) {
    return normalizeVector(vector);
  }

  for (const token of tokens) {
    const digest = createHash("sha256").update(token).digest();
    const first = digest.readUInt32BE(0) % dimensions;
    const second = digest.readUInt32BE(4) % dimensions;
    vector[first] += digest[8] % 2 === 0 ? 1 : -1;
    vector[second] += digest[9] % 2 === 0 ? 0.5 : -0.5;
  }

  return normalizeVector(vector);
}

function extractEntities(text) {
  const haystack = String(text);
  return ENTITY_FIXTURES.filter((entity) => haystack.includes(entity.name));
}

function compactText(text) {
  return String(text).replace(/\s+/g, " ").trim();
}

function firstSentence(text) {
  const cleaned = compactText(text);
  if (!cleaned) return "No content provided.";
  const match = cleaned.match(/.+?[.!?](?:\s|$)/);
  if (match?.[0]) return match[0].trim();
  return cleaned.slice(0, 160);
}

function buildSummaryPayload(body) {
  const messages = body.messages ?? [];
  const userMessage = messages.at(-1)?.content ?? "";
  const needsAbstract =
    body.response_format?.json_schema?.schema?.required?.includes("abstract") ?? false;
  const entities = extractEntities(userMessage).map((entity) => entity.name);
  const subject = entities.length > 0 ? entities.join(", ") : "the document";
  const summary = `${subject} are connected in a deterministic Lucid integration fixture.`;

  if (!needsAbstract) {
    return { summary };
  }

  return {
    summary,
    abstract: [
      `${subject} appear together in Lucid's e2e corpus so the worker pipeline can produce predictable summaries, entities, and search results.`,
      "",
      "- Tracks Apollo Project material across note, URL, file, and seeded inbox content.",
      "- Reuses Ada Lovelace as the stable reviewer name for entity extraction.",
      "- Keeps the wording deterministic so browser assertions do not depend on model drift.",
    ].join("\n"),
  };
}

function buildEntityPayload(body) {
  const userMessage = body.messages?.at(-1)?.content ?? "";
  return {
    entities: extractEntities(userMessage),
  };
}

function buildTitleBatch(body) {
  const prompt = body.messages?.at(-1)?.content ?? "";
  const entries = [...prompt.matchAll(/\[(\d+)\][\s\S]*?Hint:\s*(.+?)\nSummary:\s*(.+?)(?=\n\n\[\d+\]|\s*$)/g)];
  if (entries.length === 0) {
    console.error("[fake-openai] buildTitleBatch: regex matched no entries — prompt format may have changed");
  }
  const payload = {};
  for (const [, index, hint, summary] of entries) {
    payload[index] = deriveTitle(`${hint} ${summary}`);
  }
  return payload;
}

function deriveTitle(text) {
  if (text.includes("Apollo Project")) {
    if (text.includes("Checklist")) return "Apollo Project Checklist";
    if (text.includes("Field Research")) return "Apollo Project Field Research";
    if (text.includes("Standup")) return "Apollo Project Standup Notes";
    return "Apollo Project Briefing";
  }
  if (text.includes("Ada Lovelace")) return "Ada Lovelace Notes";
  return "Lucid Fixture Note";
}

function answerFromContext(body) {
  const prompt = body.messages?.at(-1)?.content ?? "";
  const questionMatch = prompt.match(/Question:\s*(.+)$/s);
  const question = compactText(questionMatch?.[1] ?? "");
  const entities = extractEntities(prompt).map((entity) => entity.name);
  if (question.toLowerCase().includes("apollo")) {
    return `${entities.join(", ")} appear throughout the Lucid fixture corpus for the Apollo Project.`;
  }
  return firstSentence(prompt);
}

function cleanEmail(body) {
  const prompt = body.messages?.at(-1)?.content ?? "";
  const match = prompt.match(/Email markdown:\n([\s\S]*)$/);
  return (match?.[1] ?? "").trim() || "Fixture email body.";
}

function buildChatCompletion(body) {
  const schemaName = body.response_format?.json_schema?.name ?? "";
  let content;

  if (schemaName === "document_summary") {
    content = JSON.stringify(buildSummaryPayload(body));
  } else if (schemaName === "entity_extraction") {
    content = JSON.stringify(buildEntityPayload(body));
  } else if (schemaName === "title_batch") {
    content = JSON.stringify(buildTitleBatch(body));
  } else {
    const joinedPrompt = (body.messages ?? []).map((message) => message.content ?? "").join("\n");
    if (joinedPrompt.includes("Produce a document title")) {
      content = deriveTitle(joinedPrompt);
    } else if (joinedPrompt.includes("Answer the user's question based only on the provided context")) {
      content = answerFromContext(body);
    } else if (joinedPrompt.includes("You clean email bodies for a private knowledge base")) {
      content = cleanEmail(body);
    } else {
      content = JSON.stringify(buildSummaryPayload(body));
    }
  }

  return {
    id: "chatcmpl-e2e",
    object: "chat.completion",
    created: Math.floor(Date.now() / 1000),
    model: body.model ?? "lucid-e2e-chat",
    choices: [
      {
        index: 0,
        finish_reason: "stop",
        message: {
          role: "assistant",
          content,
        },
      },
    ],
  };
}

const server = http.createServer(async (req, res) => {
  try {
    if (req.method === "GET" && req.url === "/health") {
      return json(res, 200, { ok: true });
    }

    if (req.method === "POST" && req.url === "/api/show") {
      await readJson(req);
      return json(res, 200, {
        details: { format: "gguf" },
        model_info: { "general.architecture": "fixture", "general.parameter_count": 1 },
        parameters: "num_ctx 8192",
        capabilities: ["completion", "tools", "decision"],
        template: '{{ if eq .Role "template" }}{{ else if eq .Role "instructions" }}{{ end }}',
      });
    }

    if (req.method === "POST" && req.url === "/v1/embeddings") {
      const body = await readJson(req);
      const inputs = Array.isArray(body.input) ? body.input : [body.input];
      return json(res, 200, {
        object: "list",
        data: inputs.map((input, index) => ({
          object: "embedding",
          index,
          embedding: embedText(String(input ?? "")),
        })),
        model: body.model ?? "lucid-e2e-embed",
      });
    }

    if (req.method === "POST" && req.url === "/v1/chat/completions") {
      const body = await readJson(req);
      return json(res, 200, buildChatCompletion(body));
    }

    json(res, 404, { error: { message: "Not found" } });
  } catch (error) {
    json(res, 500, {
      error: { message: error instanceof Error ? error.message : String(error) },
    });
  }
});

server.listen(port, "127.0.0.1", () => {
  const address = server.address();
  if (typeof address === "object" && address) {
    console.log(`fake-openai listening on http://127.0.0.1:${address.port}`);
  }
});

