import { cp, mkdir } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";

const require = createRequire(import.meta.url);
const source = dirname(require.resolve("pdfjs-dist/package.json"));
const target = new URL("../public/pdfjs/", import.meta.url);

await mkdir(target, { recursive: true });
const files = [["build/pdf.worker.min.mjs", "pdf.worker.min.mjs"], ["cmaps", "cmaps"],
  ["standard_fonts", "standard_fonts"], ["wasm", "wasm"], ["iccs", "iccs"]];
await Promise.all(files.map(([from, to]) => cp(join(source, from), new URL(to, target), { recursive: true })));

