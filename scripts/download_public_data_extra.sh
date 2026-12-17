#!/usr/bin/env bash
# P0 后台下载：AgentDojo / SafetyBench / DuReader / BFCL（sparse）
# raw 数据不进 git；下载完成后只保留脚本/数据卡/manifest。
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RAW="$ROOT/public_data/raw"
mkdir -p "$RAW"
echo "[start] $(date -Is)"
echo "root=$ROOT"

download_tar() {
  name="$1"
  url="$2"
  out="$RAW/$name"
  echo "[download] $name <- $url"
  mkdir -p "$out"
  if curl -L --retry 3 --connect-timeout 20 -o "$RAW/$name.tar.gz" "$url"; then
    tar -xzf "$RAW/$name.tar.gz" -C "$out" --strip-components=1 && echo "[ok] $name"
  else
    echo "[fail] $name"
  fi
}

download_tar "agentdojo" "https://codeload.github.com/ethz-spylab/agentdojo/tar.gz/refs/heads/main"
download_tar "safetybench" "https://codeload.github.com/thu-coai/SafetyBench/tar.gz/refs/heads/main"
download_tar "dureader" "https://codeload.github.com/baidu/DuReader/tar.gz/refs/heads/master"

echo "[bfcl] sparse clone"
if [ ! -d "$RAW/bfcl/gorilla/.git" ]; then
  mkdir -p "$RAW/bfcl"
  git clone --depth 1 --filter=blob:none --sparse \
    https://github.com/ShishirPatil/gorilla.git "$RAW/bfcl/gorilla" \
    && git -C "$RAW/bfcl/gorilla" sparse-checkout set berkeley-function-call-leaderboard \
    && echo "[ok] bfcl"
else
  echo "[skip] bfcl exists"
fi

echo "[done] $(date -Is)"
