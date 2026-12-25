#!/usr/bin/env bash
# 카드에 쓰는 서체 두 가지를 fonts/ 에 내려받습니다.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p fonts
if [ ! -f fonts/Pretendard-Bold.otf ]; then
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/p.zip" https://github.com/orioncactus/pretendard/releases/download/v1.3.9/Pretendard-1.3.9.zip
  unzip -o -j -q "$tmp/p.zip" "public/static/Pretendard-Regular.otf" "public/static/Pretendard-Medium.otf" \
    "public/static/Pretendard-SemiBold.otf" "public/static/Pretendard-Bold.otf" -d fonts
  rm -rf "$tmp"
fi
if [ ! -f fonts/NotoSerifKR-VF.ttf ]; then
  curl -fsSL -o fonts/NotoSerifKR-VF.ttf "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifkr/NotoSerifKR%5Bwght%5D.ttf"
fi
ls -la fonts
