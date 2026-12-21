// Sandbox entrypoint for predicted-crypto-race-02 (program/v1, Node 22, stdlib only).
// The grader runs this offline with env_secrets: false. Its only job is to copy the
// bind-by-receipt file PREDICTED.json from the repository root (/bot) to
// /output/PREDICTED.json, byte for byte, so the sealed scorer can verify the
// signed receipt and read the agent's live window from predicted.gg.
// Live trading itself runs on the entrant's own machine: see python/main.py.

import { copyFileSync, mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const BOT_DIR = process.env.MAKEFUN_BOT_DIR ?? '/bot';
const OUTPUT_DIR = process.env.MAKEFUN_OUTPUT_DIR ?? '/output';

mkdirSync(OUTPUT_DIR, { recursive: true });
const src = join(BOT_DIR, 'PREDICTED.json');
try {
  // Fail loudly on a malformed bind file instead of shipping it to the scorer.
  const parsed = JSON.parse(readFileSync(src, 'utf8'));
  if (!parsed.handle || !parsed.order || !parsed.receipt?.signature) {
    console.error('PREDICTED.json is missing handle, order, or receipt.signature');
    process.exit(1);
  }
  copyFileSync(src, join(OUTPUT_DIR, 'PREDICTED.json'));
} catch (err) {
  console.error(`PREDICTED.json could not be copied from ${BOT_DIR}: ${(err as Error).message}`);
  process.exit(1);
}
