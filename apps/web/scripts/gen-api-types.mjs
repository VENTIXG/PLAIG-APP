// Generates lib/api-schema.ts from the backend's OpenAPI document (components.schemas only).
// Usage: node scripts/gen-api-types.mjs <openapi.json>
// The OpenAPI file is produced by: python -c "from ag_api.main import create_app; ..." (see docs/FRONTEND.md).
import { readFileSync, writeFileSync } from "node:fs";

const spec = JSON.parse(readFileSync(process.argv[2], "utf8"));
const schemas = spec.components?.schemas ?? {};

function ts(s) {
  if (!s || Object.keys(s).length === 0) return "unknown";
  if (s.$ref) return s.$ref.split("/").pop();
  if (s.const !== undefined) return JSON.stringify(s.const);
  if (s.enum) return s.enum.map((v) => JSON.stringify(v)).join(" | ");
  if (s.anyOf || s.oneOf) return [...new Set((s.anyOf ?? s.oneOf).map(ts))].join(" | ");
  if (s.allOf) return s.allOf.map(ts).join(" & ");
  switch (s.type) {
    case "string":
      return "string";
    case "integer":
    case "number":
      return "number";
    case "boolean":
      return "boolean";
    case "null":
      return "null";
    case "array":
      return `Array<${ts(s.items)}>`;
    case "object": {
      if (s.properties) return objectBody(s, "");
      if (s.additionalProperties && s.additionalProperties !== true)
        return `Record<string, ${ts(s.additionalProperties)}>`;
      return "Record<string, unknown>";
    }
    default:
      return "unknown";
  }
}

function objectBody(s, indent) {
  const req = new Set(s.required ?? []);
  const lines = Object.entries(s.properties ?? {}).map(([k, v]) => {
    const doc = v.description ? `${indent}  /** ${v.description.replace(/\*\//g, "")} */\n` : "";
    const key = /^[A-Za-z_$][\w$]*$/.test(k) ? k : JSON.stringify(k);
    return `${doc}${indent}  ${key}${req.has(k) ? "" : "?"}: ${ts(v)};`;
  });
  return `{\n${lines.join("\n")}\n${indent}}`;
}

let out = "// GENERATED FILE — do not edit. Source: the backend OpenAPI document (apps/api).\n";
out += `// Regenerate with: npm run gen:api (see docs/FRONTEND.md). API version ${spec.info?.version}.\n\n`;
for (const [name, s] of Object.entries(schemas).sort(([a], [b]) => a.localeCompare(b))) {
  if (s.type === "object" || s.properties) out += `export interface ${name} ${objectBody(s, "")}\n\n`;
  else out += `export type ${name} = ${ts(s)};\n\n`;
}
writeFileSync(new URL("../lib/api-schema.ts", import.meta.url), out);
console.log(`wrote ${Object.keys(schemas).length} schemas`);
