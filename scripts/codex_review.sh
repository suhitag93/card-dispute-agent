#!/usr/bin/env bash
# Ask Codex to audit one build step. Codex runs read-only: it cannot edit files.
#   scripts/codex_review.sh <step-number> "<what to focus on>"
# Report is saved to reviews/step<N>_codex.md
set -euo pipefail

STEP="${1:?usage: codex_review.sh <step> \"<focus>\"}"
FOCUS="${2:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/reviews/step${STEP}_codex.md"
mkdir -p "$ROOT/reviews"

PROMPT="You are the code reviewer and auditor for this project. Another engineer (the architect) built Step ${STEP} of dispute_triage_agent_spec.md. Do NOT modify any files; only read and run read-only checks.

Audit Step ${STEP} against the spec. Look for:
- Bugs and logic errors (cite file:line).
- Places where the code does not meet the spec for Step ${STEP}.
- Data or label errors: cases whose golden label does not match the data that was generated.
- Security or safety problems (secrets, injection, unsafe SQL).
- Anything that would make a later step harder.
Do not review steps that have not been built yet.
${FOCUS:+Extra focus: ${FOCUS}}

Reply in markdown with a table: | # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
Then a short 'Looks good' list of things you checked and found correct. Be specific and do not pad."

# --ignore-user-config: skip MCP servers from ~/.codex/config.toml (including
# the claude server), so the review cannot call back into Claude and loop.
codex exec \
  --sandbox read-only \
  --skip-git-repo-check \
  --ignore-user-config \
  --ephemeral \
  -C "$ROOT" \
  -o "$OUT" \
  "$PROMPT" < /dev/null > "$ROOT/reviews/step${STEP}_codex.log" 2>&1   # no stdin: else codex waits for more input

echo "Codex review saved to reviews/step${STEP}_codex.md"
