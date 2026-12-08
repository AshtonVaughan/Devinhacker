#!/usr/bin/env bash
# setup.sh — one-shot environment bootstrap for a Devinhacker session.
# Idempotent: safe to re-run on resume. Exits non-zero with a specific
# BLOCKED reason on any hard failure.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$HOME/.local/bin:$PATH"

die() { echo "BLOCKED: $1" >&2; exit 1; }

# --- env contract -----------------------------------------------------------
# canonical default — set BEFORE the env-contract check; override via env
STATE_REPO="${STATE_REPO:-https://github.com/AshtonVaughan/DevinHackerFindings.git}"

for v in H1X_USER H1X_TOKEN STATE_REPO GH_TOKEN; do
  [[ -n "${!v:-}" ]] || die "missing-env $v"
done

# Devin VMs rewrite github.com through the connected-repo proxy. The private
# state repo is not a connected repo, so pin this exact URL to itself for git
# operations in this process without persisting credentials or git config.
if [[ "$STATE_REPO" == https://github.com/* ]]; then
  export GIT_CONFIG_COUNT=1
  export GIT_CONFIG_KEY_0="url.${STATE_REPO}.insteadOf"
  export GIT_CONFIG_VALUE_0="$STATE_REPO"
fi

# --- uv ---------------------------------------------------------------------
if ! command -v uv >/dev/null 2>&1; then
  echo "[setup] installing uv" >&2
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
  export PATH="$HOME/.local/bin:$PATH"
  command -v uv >/dev/null 2>&1 || die "uv-install-failed"
fi

# --- h1x (vendored, never PyPI) ---------------------------------------------
if ! command -v h1x >/dev/null 2>&1 || [[ "${1:-}" == "--force-h1x" ]]; then
  echo "[setup] installing h1x from vendor" >&2
  uv tool install --force --python 3.13 "$ROOT/vendor/h1x" >/dev/null 2>&1 \
    || uv tool install --force "$ROOT/vendor/h1x" >/dev/null 2>&1 \
    || die "h1x-install-failed"
fi
command -v h1x >/dev/null 2>&1 || die "h1x-not-on-path"

# --- h1x credentials ----------------------------------------------------------
CFG="$HOME/.config/h1x/config.json"
mkdir -p "$(dirname "$CFG")"
cat > "$CFG" <<EOF
{
  "identifier": "$H1X_USER",
  "token": "$H1X_TOKEN"
}
EOF
chmod 600 "$CFG" 2>/dev/null || true

# --- state repo ---------------------------------------------------------------
if [[ ! -d "$ROOT/state/.git" ]]; then
  rm -rf "$ROOT/state"
  # embed token for https push/pull; never echo it
  url="${STATE_REPO/https:\/\//https://x-access-token:${GH_TOKEN}@}"
  echo "[setup] cloning state repo" >&2
  git clone --quiet "$url" "$ROOT/state" 2>/dev/null \
    || die "state-repo-clone-failed (does the private repo exist and GH_TOKEN have access?)"
  # scrub token from stored remote url — use a credential helper instead
  cd "$ROOT/state"
  git remote set-url origin "$STATE_REPO"
  git config credential.helper '!f() { echo "username=x-access-token"; echo "password=$GH_TOKEN"; }; f'
  git config user.name "devinhacker-session"
  git config user.email "devinhacker@local"
  cd "$ROOT"
else
  echo "[setup] state repo present, pulling" >&2
  git -C "$ROOT/state" pull --rebase --quiet || die "state-repo-pull-failed"
fi

# --- recon tools (best-effort; missing tools are recorded, not fatal) ---------
if command -v apt-get >/dev/null 2>&1 && [[ ! -f "$ROOT/.tools-installed" ]]; then
  echo "[setup] installing recon tools (best-effort)" >&2
  sudo apt-get update -qq >/dev/null 2>&1 || true
  sudo apt-get install -y -qq jq curl git ffuf ncat unzip >/dev/null 2>&1 || true
  # go-based tools as prebuilt static binaries (compiling them per-session
  # would burn minutes of every cartridge's life)
  arch=$(uname -m)
  case "$arch" in x86_64) a=amd64;; aarch64|arm64) a=arm64;; *) a="";; esac
  mkdir -p "$HOME/.local/bin"
  for t in subfinder httpx katana gau; do
    command -v "$t" >/dev/null 2>&1 && continue
    [[ -z "$a" ]] && break
    case "$t" in
      subfinder) repo="projectdiscovery/subfinder";;
      httpx)     repo="projectdiscovery/httpx";;
      katana)    repo="projectdiscovery/katana";;
      gau)       repo="lc/gau";;
    esac
    url=$(curl -fsSL -m 20 "https://api.github.com/repos/$repo/releases/latest" 2>/dev/null \
      | grep -oE "\"browser_download_url\": \"[^\"]+\"" | cut -d'"' -f4 \
      | grep -iE "linux[_-]${a}\.(zip|tar\.gz)$" | grep -viE 'checksum|\.sig|\.md5' | head -1 || true)
    [[ -z "$url" ]] && { echo "[setup] no release asset for $t — tool will be missing" >&2; continue; }
    tmp=$(mktemp -d)
    if curl -fsSL -m 60 "$url" -o "$tmp/pkg" 2>/dev/null; then
      case "$url" in
        *.zip)    (cd "$tmp" && unzip -o -q pkg && chmod +x "$t" 2>/dev/null && mv "$t" "$HOME/.local/bin/") 2>/dev/null;;
        *.tar.gz) (cd "$tmp" && tar xzf pkg && chmod +x "$t" 2>/dev/null && mv "$t" "$HOME/.local/bin/") 2>/dev/null;;
      esac
    fi
    rm -rf "$tmp"
  done
  command -v subfinder >/dev/null 2>&1 || echo "[setup] WARN: recon toolset incomplete — record gaps in PROGRESS.md" >&2
  touch "$ROOT/.tools-installed"
fi
mkdir -p "$ROOT/state"

# --- verify -------------------------------------------------------------------
if h1x me >/dev/null 2>&1; then
  echo "[setup] OK — h1x authed, state repo ready"
else
  die "h1x-auth-failed (check H1X_USER/H1X_TOKEN)"
fi
