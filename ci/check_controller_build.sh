#!/usr/bin/env bash
# Recompile only the four trusted controls in this checkout. Do not pass submitted C here.
set -euo pipefail
src="$(cd "$(dirname "$0")/../src/copperloop/firmware/controls" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for stem in constant threshold hysteresis persistent; do
  clang -target riscv32-unknown-elf -march=rv32i -mabi=ilp32 -mno-relax \
    -Os -ffreestanding -fno-unwind-tables -fno-stack-protector -nostdlib \
    -c "$src/$stem.c" -o "$tmp/step.o"
  llvm-objdump -dr "$tmp/step.o" >"$tmp/step.dump"
  if grep -q R_RISCV "$tmp/step.dump"; then
    echo "Unresolved relocations in $stem" >&2
    exit 1
  fi
  llvm-objcopy -O binary -j .text "$tmp/step.o" "$tmp/code.bin"
  python3 -c 'import sys;print(open(sys.argv[1],"rb").read().hex())' "$tmp/code.bin" >"$tmp/code.hex"
  if [[ "${1:-}" == "--write" ]]; then
    cp "$tmp/code.hex" "$src/$stem.hex"
  fi
  cmp "$tmp/code.hex" "$src/$stem.hex"
  echo "$stem OK"
done
