#!/usr/bin/env bash
# 后台下载 DuReader-2.0 全量数据（raw + preprocessed）
# raw 数据不进 git；约 4.4 GB 压缩包，解压后更大，先确认磁盘空间。
set -u

DATA_DIR="$(cd "$(dirname "$0")/.." && pwd)/public_data/raw/dureader/DuReader-2.0/data"
cd "$DATA_DIR" || exit 1

echo "[start] $(date -Is)"
echo "data_dir=$DATA_DIR"

download() {
  local url="$1"
  local file="$2"
  if [ -s "$file" ]; then
    echo "[resume] $file ($(du -h "$file" | cut -f1))"
  else
    echo "[download] $file <- $url"
  fi
  curl -L -C - --retry 3 --retry-delay 5 --connect-timeout 30 -o "$file" "$url" \
    || curl -L --retry 3 --retry-delay 5 --connect-timeout 30 -o "$file" "$url"
  echo "[curl-exit] $? $file"
}

download "https://dataset-bj.cdn.bcebos.com/dureader/dureader_raw.zip" "dureader_raw.zip"
download "https://dataset-bj.cdn.bcebos.com/dureader/dureader_preprocessed.zip" "dureader_preprocessed.zip"

echo "[md5] verifying"
if md5sum -c md5sum.txt; then
  echo "[md5] ok"
else
  echo "[md5] FAILED"
  exit 1
fi

echo "[unzip] raw"
unzip -o dureader_raw.zip
echo "[unzip] preprocessed"
unzip -o dureader_preprocessed.zip

echo "[done] $(date -Is)"
