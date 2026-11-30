#!/usr/bin/env bash
# Helper for the `review-exercise` skill in this repository.
#
#   lab.sh local <session>      validate the target branch and exercise file (offline)
#   lab.sh secrets <session>    look for committed secrets (prints locations and masked
#                               context, never values)
#   lab.sh snapshot <session> [branch]
#                               copy a branch's committed files to a temp dir, without secret files
#
# <session> accepts 3, 03, s3, s03, session_3, session_03.
#
# The target is `session_XX`/`session_X` when that branch exists; otherwise it is
# the current branch. There is no LIDR upstream: this repo has no reference mirror.
set -euo pipefail

die() { echo "ERROR: $*" >&2; exit 1; }

USAGE="usage: lab.sh local|secrets <session> | snapshot <session> [branch]"
[ $# -ge 2 ] || die "$USAGE"
CMD="$1"
BRANCH="${3:-}"
[ $# -eq 2 ] || { [ $# -eq 3 ] && [ "$CMD" = snapshot ]; } || die "$USAGE"
RAW="$(printf '%s' "$2" | tr '[:upper:]' '[:lower:]')"
[[ "$RAW" =~ ^(session[_-]?|s)?([0-9]{1,2})$ ]] || die "cannot read a session number from '$2' (try: 3, 03, session_03)"
N=$((10#${BASH_REMATCH[2]}))
[ "$N" -ge 2 ] || die "exercises start at session 2 (session 1 is introductory)"
NN="$(printf '%02d' "$N")"

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || die "not inside a Git repository (run: git init -b main)"
cd "$ROOT"

PROJECT_DIR="estimador-cag"
STUDENT_PATHS=("estimador-cag" "openspec")

# Local and remote branches that belong to this session (padded or not).
session_branches() {
  git for-each-ref --format='%(refname:short)' refs/heads refs/remotes |
    { grep -E "(^|/)session_0*${N}$" || true; } |
    { grep -vE '(^|/)refine/' || true; }
}

# Branches reviewed when the user does not name one: the session branches if
# they exist, otherwise the current branch.
target_branches() {
  local list current
  list="$(session_branches)"
  if [ -n "$list" ]; then
    printf '%s\n' "$list"
  else
    current="$(git branch --show-current)"
    [ -n "$current" ] || die "detached HEAD: switch to a branch or name the branch with snapshot <session> <branch>"
    printf '%s\n' "$current"
  fi
}

# Exercise file names for this session, padded and unpadded.
exercise_names() {
  printf 's%s_exercise.txt\n' "$NN"
  [ "$N" -lt 10 ] && printf 's%s_exercise.txt\n' "$N"
}

cmd_local() {
  echo "SESSION=$NN"
  echo "PROJECT_DIR=$PROJECT_DIR"
  echo "CURRENT_BRANCH=$(git branch --show-current)"

  # Reports are gitignored, so they never count as dirty.
  local dirty student_dirty b targets
  dirty="$(git status --porcelain --untracked-files=all | wc -l | tr -d ' ')"
  echo "UNCOMMITTED_PATHS=$dirty"

  student_dirty="$(git status --porcelain --untracked-files=all -- "${STUDENT_PATHS[@]}" | wc -l | tr -d ' ')"
  echo "STUDENT_UNCOMMITTED_PATHS=$student_dirty"

  targets="$(target_branches)"
  printf '%s\n' "$targets" | while read -r b; do
    [ -n "$b" ] || continue
    echo "STUDENT_BRANCH=$b $(git rev-parse --short "$b")"
  done

  if git show-ref --verify --quiet "refs/heads/refine/session_$NN"; then
    echo "REFINE_BRANCH=refine/session_$NN"
  fi

  # Exercise file: working tree, then the target branches, then main.
  local names=() p ref refs=()
  while IFS= read -r p; do names+=("$p"); done < <(exercise_names)
  for p in "${names[@]}"; do
    [ -f "$p" ] && echo "EXERCISE=worktree:$p $(git hash-object "$p")"
  done

  while IFS= read -r ref; do refs+=("$ref"); done < <(printf '%s\n' "$targets"; echo main)
  for ref in $(printf '%s\n' "${refs[@]}" | awk '!seen[$0]++'); do
    git rev-parse --verify --quiet "refs/heads/$ref" >/dev/null ||
      git rev-parse --verify --quiet "refs/remotes/$ref" >/dev/null || continue
    for p in "${names[@]}"; do
      if git cat-file -e "$ref:$p" 2>/dev/null; then
        echo "EXERCISE=$ref:$p $(git rev-parse "$ref:$p")"
      fi
    done
  done
}

# Turns `git grep -n` lines (ref:file:line:text) into locations plus masked context.
# No character of a hit is printed. Text after a hit is dropped, because it may hold
# the rest of a split key. Before it, only plain words and punctuation survive.
# (No regex intervals below: some awk versions don't support them.)
mask_key_hits() {
  LC_ALL=C awk '
    # Only short names in a single case, without digits or hyphens.
    function plain(w) {
      return length(w) <= 24 && w ~ /^_*(([a-z]+_*)+|([A-Z]+_*)+)$/ && w !~ /^(sk|ant|proj)$/
    }
    function redact(s,    out, w) {
      out = ""
      while (match(s, /[A-Za-z0-9_-]+/)) {
        w = substr(s, RSTART, RLENGTH)
        out = out substr(s, 1, RSTART - 1) (plain(w) ? w : "<x>")
        s = substr(s, RSTART + RLENGTH)
      }
      return out s
    }
    function longest_run(s,    n, i, part, max) {
      n = split(s, part, /[_-]/)
      max = 0
      for (i = 1; i <= n; i++) if (length(part[i]) > max) max = length(part[i])
      return max
    }
    function yn(c) { return c ? "yes" : "no" }
    {
      split($0, f, ":")
      loc = f[1] ":" f[2] ":" f[3]
      print "POSSIBLE_KEY=" loc
      rest = substr($0, length(loc) + 2)
      seen = ""
      while (match(rest, /sk-[A-Za-z0-9_-]+/)) {
        start = RSTART
        len = RLENGTH
        hit = substr(rest, start, len)
        before = seen substr(rest, 1, start - 1)
        seen = before hit
        rest = substr(rest, start + len)
        if (len < 23) continue

        body = substr(hit, 4)
        glued = before ~ /[A-Za-z0-9_-]$/
        url = before ~ /:\/\/[^ \t"\047<>]*$/
        facts = "length=" len " longest_run=" longest_run(body)
        facts = facts " digits=" yn(body ~ /[0-9]/) " uppercase=" yn(body ~ /[A-Z]/)
        facts = facts " inside_word=" yn(glued) " in_url=" yn(url)
        facts = facts " placeholder_word=" yn(tolower(body) ~ /fake|dummy|test|example|placeholder|your|xxxx/)

        # Whatever touches the hit belongs to the same token, so it is masked too.
        if (glued) { sub(/[A-Za-z0-9_-]+$/, "", before); tail = "<x>" } else tail = ""
        gsub(/:\/\/[^\/ ]*@/, "://<x>@", before)
        # Mask first, then shorten: cutting first could leave a fragment that looks plain.
        ctx = redact(before) tail "<KEY>"
        if (length(ctx) > 80) ctx = "..." substr(ctx, length(ctx) - 79)
        print "  KEY_FACTS=" facts
        print "  KEY_CONTEXT=" ctx
      }
    }'
}

# Never prints secret values. Template files are expected to exist.
cmd_secrets() {
  echo "SESSION=$NN"
  local b targets
  targets="$(target_branches)"
  printf '%s\n' "$targets" | while read -r b; do
    [ -n "$b" ] || continue
    echo "SCANNED=$b"
    git ls-tree -r --name-only "$b" |
      { grep -E '(^|/)(\.env(\..+)?|[^/]+\.env|secrets\.toml)$' || true; } |
      { grep -vE '\.env\.examples?$' || true; } |
      sed "s|^|TRACKED_SECRET_FILE=$b:|"
    git log --format= --name-only "$b" -- '*.env' '*.env.*' '*secrets.toml' |
      { grep -vE '\.env\.examples?$' || true; } | sort -u |
      sed "/^$/d; s|^|SECRET_FILE_IN_HISTORY=$b:|"
    # The skill assets contain example keys; they are not the student's code.
    { git grep -nIE 'sk-(ant-|proj-)?[A-Za-z0-9_-]{20,}' "$b" -- . ':!.agents' ':!.opencode' || true; } |
      mask_key_hits
  done
}

# Committed files only, outside the repo, so tests can't reach the working tree or local secrets.
cmd_snapshot() {
  local targets b="$BRANCH" dir
  targets="$(target_branches)"
  if [ -z "$b" ]; then
    [ "$(printf '%s' "$targets" | grep -c .)" -eq 1 ] ||
      die "name the branch: lab.sh snapshot $NN <branch>"
    b="$targets"
  fi
  printf '%s\n' "$targets" | grep -qxF -- "$b" || die "'$b' is not a target branch of session $NN"

  dir="$(mktemp -d "${TMPDIR:-/tmp}/lab-snapshot.XXXXXX")"
  git archive "$b" | tar -x -C "$dir"
  # Drop committed secret files, and absolute symlinks that could point back to real ones.
  find "$dir" \( -type f -o -type l \) \
    \( -name '.env' -o -name '.env.*' -o -name '*.env' -o -name '.envrc' -o -name 'secrets.toml' \) \
    ! -name '.env.example' ! -name '.env.examples' -delete
  find "$dir" -type l -lname '/*' -delete
  # Not tracked, so normally absent; remove them if a stray copy slipped in.
  rm -rf "$dir/.venv" "$dir/.git"

  echo "SNAPSHOT_BRANCH=$b $(git rev-parse --short "$b")"
  echo "SNAPSHOT_DIR=$dir"
  if command -v cygpath >/dev/null 2>&1; then
    echo "SNAPSHOT_DIR_WIN=$(cygpath -w "$dir")"
  fi
}

case "$CMD" in
  local) cmd_local ;;
  secrets) cmd_secrets ;;
  snapshot) cmd_snapshot ;;
  *) die "unknown command '$CMD' ($USAGE)" ;;
esac
