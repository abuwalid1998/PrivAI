#!/usr/bin/env bash
# Installs what PrivAI Guard needs, downloads the project and prepares it.
# Linux (Ubuntu, Debian, Fedora, RHEL family, Arch, openSUSE) and macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/abuwalid1998/PrivAI/main/install.sh | bash
#
# Options (after a download: ./install.sh <options>; with curl: ... | bash -s -- <options>):
#   --dir <folder>       where to put the project (default: ./PrivAI)
#   --start              start PrivAI when everything is ready
#   --check              run the tests at the end
#   --no-ocr             leave out Tesseract, which reads scanned images
#   --enterprise <host name> <admin email> [institution code]
#                        prepare the Docker edition instead of the local one
#
# Safe to run again: it updates the project and keeps your data.
set -euo pipefail

REPO=${PRIVAI_REPO:-https://github.com/abuwalid1998/PrivAI.git}
BRANCH=${PRIVAI_BRANCH:-main}

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
warn() { printf 'Note: %s\n' "$*" >&2; }
die() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

as_root() {
  if [ "$(id -u)" = 0 ]; then "$@"
  elif have sudo; then echo "Administrator rights are needed for: $*"; sudo "$@"
  else return 1; fi
}

pkgs() {  # pkgs <package>...: install with whatever package manager this system has
  if [ "$OS" = darwin ]; then
    have brew || { warn "Homebrew is not installed (https://brew.sh)."; return 1; }
    brew install "$@"
  elif have apt-get; then
    [ -n "${APT_FRESH:-}" ] || { as_root apt-get update -q || return 1; APT_FRESH=1; }
    as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "$@"
  elif have dnf; then as_root dnf install -y -q "$@"
  elif have pacman; then as_root pacman -S --needed --noconfirm "$@"
  elif have zypper; then as_root zypper --non-interactive install "$@"
  else warn "No known package manager was found."; return 1; fi
}

fetch() { curl -fsSL --retry 3 --connect-timeout 20 -o "$2" "$1" || die "could not download $1"; }

verify() {  # verify <file> <expected sha256>
  local got
  if have sha256sum; then got=$(sha256sum "$1"); else got=$(shasum -a 256 "$1"); fi
  [ -n "$2" ] && [ "${got%% *}" = "$2" ] || die "the download $(basename "$1") does not match its checksum. Nothing was installed from it."
}

basics() {
  local need=()
  have git || need+=(git)
  have curl || need+=(curl)
  have tar || need+=(tar)
  have openssl || need+=(openssl)
  if [ ${#need[@]} -gt 0 ]; then
    if [ "$OS" = darwin ] && ! have brew; then
      die "git is missing. Run 'xcode-select --install', then run this again."
    fi
    say "Installing ${need[*]}"
    if have apt-get; then need+=(ca-certificates); fi
    pkgs "${need[@]}" || die "please install ${need[*]} and run this again."
  fi
}

ocr() {
  if have tesseract && grep -qx ara <<<"$(tesseract --list-langs 2>&1)"; then return; fi
  say "Installing Tesseract with English and Arabic, to read scanned images"
  local p
  if [ "$OS" = darwin ]; then p=(tesseract tesseract-lang)
  elif have apt-get; then p=(tesseract-ocr tesseract-ocr-eng tesseract-ocr-ara)
  elif have pacman; then p=(tesseract tesseract-data-eng tesseract-data-ara)
  elif have zypper; then p=(tesseract-ocr tesseract-ocr-traineddata-arabic)
  else p=(tesseract tesseract-langpack-ara); fi
  pkgs "${p[@]}" || warn "Tesseract could not be installed. Everything works except reading scanned images."
}

project() {
  local here
  here=$(cd "$(dirname "${BASH_SOURCE[0]:-/nonexistent}")" 2>/dev/null && pwd || true)
  # Run from inside a copy of the project: prepare that copy as it is
  if [ -z "$DIR" ] && [ -n "$here" ] && [ -f "$here/privai.py" ]; then ROOT=$here; return; fi
  DIR=${DIR:-$PWD/PrivAI}
  if [ -d "$DIR/.git" ] && [ -f "$DIR/privai.py" ]; then
    say "Updating the project in $DIR"
    git -C "$DIR" pull --ff-only || die "the project in $DIR has changes that prevent an update. Commit or remove them, then run this again."
  elif [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
    die "$DIR already exists and is not PrivAI. Choose another folder with --dir."
  else
    say "Downloading the project to $DIR"
    git clone --branch "$BRANCH" "$REPO" "$DIR" || die "could not download the project from $REPO"
  fi
  ROOT=$(cd "$DIR" && pwd)
}

find_python() {  # Python 3.11 to 3.13 that can create virtual environments
  local p
  for p in "$ROOT/.venv/bin/python" python3.12 python3.13 python3.11 python3; do
    if have "$p" && "$p" -c 'import sys, venv, ensurepip; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; then
      PYTHON=$(command -v "$p"); return 0
    fi
  done
  return 1
}

private_python() {
  say "Getting a private copy of Python 3.12 (your system's Python stays as it is)"
  local cpu os tmp name
  case "$ARCH" in x86_64) cpu=x86_64 ;; arm64) cpu=aarch64 ;; esac
  if [ "$OS" = darwin ]; then os=apple-darwin; else os=unknown-linux-gnu; fi
  name=uv-$cpu-$os.tar.gz
  tmp=$(mktemp -d)
  fetch "https://github.com/astral-sh/uv/releases/latest/download/$name" "$tmp/$name"
  fetch "https://github.com/astral-sh/uv/releases/latest/download/$name.sha256" "$tmp/sum"
  verify "$tmp/$name" "$(cut -d' ' -f1 "$tmp/sum")"
  tar -xzf "$tmp/$name" -C "$tmp" --strip-components 1
  UV_PYTHON_INSTALL_DIR="$ROOT/.tools/python" "$tmp/uv" python install --no-bin 3.12 || die "Python could not be downloaded."
  PYTHON=$(UV_PYTHON_INSTALL_DIR="$ROOT/.tools/python" "$tmp/uv" python find --managed-python 3.12)
  rm -rf "$tmp"
}

node_ok() { have "$1" && "$1" -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>22||(a===22&&b>=12)||(a===20&&b>=19)?0:1)' 2>/dev/null; }

private_node() {
  say "Getting a private copy of Node.js 22, to build the interface"
  local cpu tmp base file sum
  case "$ARCH" in x86_64) cpu=x64 ;; arm64) cpu=arm64 ;; esac
  base=https://nodejs.org/dist/latest-v22.x
  tmp=$(mktemp -d)
  fetch "$base/SHASUMS256.txt" "$tmp/sums"
  read -r sum file < <(grep -E "node-v[0-9.]+-$OS-$cpu\.tar\.gz$" "$tmp/sums") || die "no Node.js build was found for this computer."
  fetch "$base/$file" "$tmp/$file"
  verify "$tmp/$file" "$sum"
  rm -rf "$ROOT/.tools/node" && mkdir -p "$ROOT/.tools/node"
  tar -xzf "$tmp/$file" -C "$ROOT/.tools/node" --strip-components 1
  rm -rf "$tmp"
}

local_edition() {
  [ "$OCR" = 1 ] && ocr
  find_python || private_python
  echo "Python: $("$PYTHON" --version), $PYTHON"
  if ! node_ok node || ! have npm; then node_ok "$ROOT/.tools/node/bin/node" || private_node; fi
  say "Preparing PrivAI. The first time takes a few minutes."
  "$PYTHON" "$ROOT/privai.py" --prepare
  if [ "$CHECK" = 1 ]; then "$PYTHON" "$ROOT/privai.py" --check; fi
  say "PrivAI is ready"
  if [ "$START" = 1 ]; then exec "$ROOT/.venv/bin/python" "$ROOT/privai.py"; fi
  printf 'Start it with:\n\n  "%s/.venv/bin/python" "%s/privai.py"\n\n' "$ROOT" "$ROOT"
  have ollama || echo "For AI-written reports, also install Ollama (https://ollama.com). The built-in analyst works without it."
}

enterprise_edition() {
  [ "$OS" = linux ] || warn "The enterprise edition is meant for a Linux server."
  if ! docker compose version >/dev/null 2>&1; then
    say "Installing Docker"
    if have apt-get; then pkgs docker.io docker-compose-v2 docker-buildx || pkgs docker.io docker-compose docker-buildx
    else false; fi || die "please install Docker with the Compose plugin (https://docs.docker.com/engine/install/) and run this again."
    if have systemctl; then as_root systemctl enable --now docker || true; fi
  fi
  local d=(docker)
  if ! docker info >/dev/null 2>&1; then
    if [ "$(id -u)" != 0 ] && have sudo && sudo docker info >/dev/null 2>&1; then d=(sudo docker)
    else die "Docker is installed but not running. Start it and run this again."; fi
  fi
  cd "$ROOT/deployment/compose"
  ./setup.sh "${ENT[@]}"
  say "Building the images. The first time takes several minutes."
  "${d[@]}" compose build
  say "The enterprise edition is ready"
  printf 'Start it with:\n\n  cd "%s/deployment/compose" && %s compose up -d\n\nNext steps, such as your own certificate and single sign-on, are in docs/deployment.md.\n' "$ROOT" "${d[*]}"
}

main() {
  DIR="" START=0 CHECK=0 OCR=1 ENT=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --dir) DIR=${2:?--dir needs a folder}; shift 2 ;;
      --start) START=1; shift ;;
      --check) CHECK=1; shift ;;
      --no-ocr) OCR=0; shift ;;
      --enterprise)
        [ $# -ge 3 ] || die "use: --enterprise <host name> <admin email> [institution code]"
        ENT=("$2" "$3"); shift 3
        if [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then ENT+=("$1"); shift; fi ;;
      -h|--help) echo "See the comments at the top of this file, or README.md."; exit 0 ;;
      *) die "unknown option $1" ;;
    esac
  done
  case "$(uname -s)" in Linux) OS=linux ;; Darwin) OS=darwin ;; *) die "use install.ps1 on Windows." ;; esac
  case "$(uname -m)" in x86_64|amd64) ARCH=x86_64 ;; aarch64|arm64) ARCH=arm64 ;; *) die "this processor ($(uname -m)) is not supported." ;; esac
  if [ "$OS" = linux ] && [ -e /etc/alpine-release ]; then die "Alpine Linux is not supported: some packages have no builds for it."; fi
  basics
  project
  if [ ${#ENT[@]} -gt 0 ]; then enterprise_edition; else local_edition; fi
}

# Everything is in functions, so a download that breaks off half way runs nothing
main "$@"
