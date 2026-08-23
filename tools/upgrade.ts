/**
 * Regenerate every piece of format data from a newer Automate APK.
 *
 *   npm run upgrade -- /path/to/automate.apk
 *   npm run upgrade -- /path/to/jadx-output       # already decompiled
 *
 * The upgrade used to be six commands in a fixed order, three of which took a
 * different kind of path argument, and one of which wrote somewhere you then
 * had to copy from. Running them out of order, or stopping after the ones that
 * looked like they worked, left the data half-updated — and half-updated data
 * reads flows wrongly rather than refusing them.
 *
 * This runs them in order, stops at the first failure, and finishes by printing
 * what the release changed. It does not decide whether the result is right:
 * that is `npm test` against real flows, which it tells you to run.
 *
 * Set JADX to a jadx binary if it is not on PATH.
 */

import { execFileSync, spawnSync } from 'node:child_process';
import {
  copyFileSync,
  existsSync,
  mkdtempSync,
  readFileSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..');
const DATA = join(REPO, 'src', 'data');

const target = process.argv[2];
if (!target || !existsSync(target)) {
  console.error('usage: npm run upgrade -- <automate.apk | jadx-output-dir>');
  process.exit(2);
}

function run(label: string, cmd: string, args: string[], opts: { stdoutTo?: string } = {}) {
  process.stderr.write(`\n── ${label}\n`);
  const res = spawnSync(cmd, args, {
    cwd: REPO,
    stdio: opts.stdoutTo ? ['inherit', 'pipe', 'inherit'] : 'inherit',
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  });
  if (res.status !== 0) {
    console.error(`\n${label} failed (exit ${res.status}). Nothing further was run.`);
    process.exit(1);
  }
  if (opts.stdoutTo) {
    // Written only after a clean exit, so a failure cannot truncate the file.
    writeFileSync(opts.stdoutTo, res.stdout);
  }
}

/** Decompile the APK, unless we were handed a decompile already. */
function sources(): string {
  if (statSync(target).isDirectory()) return resolve(target);

  const jadx = process.env.JADX ?? 'jadx';
  const out = mkdtempSync(join(tmpdir(), 'automate-jadx-'));
  process.stderr.write(`\n── decompiling ${target} (a few minutes)\n`);
  // --show-bad-code: jadx stubs out a few methods it cannot restructure, and
  // a stub parses into a layout that is confidently wrong. The fallback at
  // least shows the instructions, and the generator refuses what it cannot
  // read either way.
  const res = spawnSync(jadx, ['-j', '4', '--show-bad-code', '-d', out, resolve(target)], {
    stdio: ['inherit', 'ignore', 'inherit'],
  });
  if (res.status !== 0) {
    console.error(
      `\njadx failed or is not installed. Install it from ` +
        `https://github.com/skylot/jadx, or set JADX=/path/to/jadx.\n` +
        `You can also decompile yourself and pass the output directory instead.`,
    );
    process.exit(1);
  }
  return out;
}

const root = sources();
const src = existsSync(join(root, 'sources')) ? join(root, 'sources') : root;

// Keep the current schema so the diff at the end has something to compare to.
const before = join(mkdtempSync(join(tmpdir(), 'automate-prev-')), 'schema.json');
copyFileSync(join(DATA, 'schema.json'), before);

run('schema + catalog + format version', 'python3', ['tools/generate_schema.py', root, DATA]);
run('expression table', 'python3', ['tools/generate_exprtable.py', src]);
run('required arguments', 'python3', ['tools/generate_required.py', src], {
  stdoutTo: join(DATA, 'required.json'),
});
run('block index', 'npx', ['tsx', 'tools/blocks.ts', '--write-index']);
run('stats', 'npx', ['tsx', 'tools/generate-stats.ts']);

process.stderr.write('\n── what this release changed\n');
// diff_schema exits 1 when anything changed, which is the normal case here.
try {
  execFileSync('python3', ['tools/diff_schema.py', before, join(DATA, 'schema.json')], {
    cwd: REPO,
    stdio: 'inherit',
  });
} catch {
  /* a non-zero exit only means "there were changes" */
}

const format = JSON.parse(readFileSync(join(DATA, 'format.json'), 'utf8'));
process.stderr.write(
  `\nData now describes Automate ${format.app}, format v${format.version}.\n\n` +
    `Nothing above proves the result is right. Do this next:\n\n` +
    `  npx tsx tools/fetch-community.ts corpus --max 400 --min-statements 25\n` +
    `  npm run audit -- corpus       # every flow this build cannot read\n` +
    `  FLO_FIXTURES=corpus npm test  # byte-exact round trip on the ones it can\n` +
    `  npm test                      # the generated-data invariants\n\n` +
    `A clean audit on flows written by the new release is the evidence.\n`,
);
