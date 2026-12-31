"""Size warnings for a piece before it is filed. A piece that spans several files, or names a large file or a long function, is far
more likely to split in the middle of a build. Advisory only: it never blocks filing. The shape comes from Agent Manager's own
classifier and size limits (src/task-shape.js, src/named-file-sizes.js), run once for all the texts."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

NOT_CHECKED = "size not checked"

_SCRIPT = """
const core = process.argv[1];
const { classifyTaskShape } = require(core + '/src/task-shape.js');
const { namedFileSizes } = require(core + '/src/named-file-sizes.js');
const rows = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(rows.map((r) => {
  const out = [];
  const shape = classifyTaskShape({ title: r.title, promptContext: { rawText: r.body } });
  // The classifier also says multi-file for wording alone ("every ..."): with no source file named there is nothing to split by.
  if (shape.class === 'multi-file' && !shape.reasons.some((x) => x.startsWith('0 source files'))) {
    out.push('size: spans several files (' + shape.reasons.join('; ') + '). Split it into pieces that each name their files');
  }
  for (const line of namedFileSizes([r.title, r.body], { repoRoot: r.repoRoot }).large) out.push('size: large: ' + line);
  return out;
})));
"""


def lint_sizes(rows: list[dict], am_core: Path) -> list[list[str]]:
    """rows: {title, body, repoRoot}. Returns one warning list per row; [NOT_CHECKED] for each when the check cannot run."""
    if not rows:
        return []
    try:
        done = subprocess.run(["node", "-e", _SCRIPT, str(am_core)], input=json.dumps(rows), capture_output=True,
                              text=True, timeout=10, check=True)
        out = json.loads(done.stdout.strip().splitlines()[-1])
        if len(out) == len(rows):
            return out
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return [[NOT_CHECKED] for _ in rows]
