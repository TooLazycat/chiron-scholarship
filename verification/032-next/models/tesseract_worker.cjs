// Isolated benchmark worker, restricted to preinstalled packages and local model bytes.
const fs = require("node:fs");
const path = require("node:path");
const { performance } = require("node:perf_hooks");
const { createHash } = require("node:crypto");
const { createWorker, OEM, PSM } = require("tesseract.js");
const wasmFeatures = require("wasm-feature-detect");

async function main() {
  const [langPath, segmentation, ...files] = process.argv.slice(2);
  if (!["AUTO", "SINGLE_BLOCK"].includes(segmentation)) throw new Error("Unknown page segmentation");
  const bytes = fs.readFileSync(path.join(langPath, "kor.traineddata"));
  const actual = createHash("sha256").update(bytes).digest("hex");
  if (actual !== "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2") {
    throw new Error("Unexpected Korean language data");
  }
  const started = performance.now();
  const worker = await createWorker("kor", OEM.LSTM_ONLY, {
    langPath: path.resolve(langPath), gzip: false, cacheMethod: "none"
  });
  const setupMs = performance.now() - started;
  const pages = [];
  try {
    await worker.setParameters({ tessedit_pageseg_mode: PSM[segmentation] });
    for (const file of files) {
      const begin = performance.now();
      const result = await worker.recognize(fs.readFileSync(file), {}, { text: true, blocks: true });
      const elapsedMs = performance.now() - begin;
      const lines = (result.data.blocks || []).flatMap(block =>
        block.paragraphs.flatMap(paragraph => paragraph.lines.map(line =>
          ({ text: line.text.trim(), bbox: line.bbox })
        ))
      );
      pages.push({ file: path.basename(file), elapsed_ms: Math.round(elapsedMs), text: result.data.text, lines });
    }
  } finally {
    await worker.terminate();
  }
  const variant = (await wasmFeatures.relaxedSimd()) ? "-relaxedsimd" : (await wasmFeatures.simd()) ? "-simd" : "";
  const stem = "tesseract.js-core/tesseract-core" + variant + "-lstm";
  const components = {};
  for (const name of ["tesseract.js/src/index.js", "tesseract.js/src/worker-script/index.js", stem + ".js", stem + ".wasm"]) {
    const file = fs.readFileSync(require.resolve(name));
    components[name] = { bytes: file.length, sha256: createHash("sha256").update(file).digest("hex") };
  }
  console.log(JSON.stringify({
    node: process.version, segmentation, wrapper: require("tesseract.js/package.json").version,
    core: require("tesseract.js-core/package.json").version,
    traineddata_sha256: actual, traineddata_bytes: bytes.length, components,
    setup_ms: Math.round(setupMs), peak_process_rss_bytes: process.resourceUsage().maxRSS * 1024, pages
  }));
}

main().catch(err => { console.error(err); process.exitCode = 1; });
