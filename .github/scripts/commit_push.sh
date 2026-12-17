#!/usr/bin/env bash
# Commit the given paths (missing ones are skipped) and push to the current branch.
# Several workflows and sessions push to the same branch, so a push can be rejected
# because someone else pushed first. Rebase onto the latest and retry with backoff.
# Usage: commit_push.sh "commit message" path [path ...]
set -u
msg="$1"; shift
branch="${GITHUB_REF_NAME:-main}"
git config user.name "quant-bot"
git config user.email "quant-bot@users.noreply.github.com"
for p in "$@"; do [ -e "$p" ] && git add -- "$p"; done
if git diff --cached --quiet; then echo "nothing to commit"; exit 0; fi
git commit -q -m "$msg"
for i in 1 2 3 4 5 6; do
  if git pull --rebase --autostash -X theirs origin "$branch" && git push origin "HEAD:$branch"; then
    echo "pushed on try $i"; exit 0
  fi
  git rebase --abort 2>/dev/null || true
  sleep $((i * i * 3))
done
echo "::error::push failed after 6 tries"; exit 1
