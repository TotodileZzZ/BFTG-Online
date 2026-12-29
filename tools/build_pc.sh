#!/usr/bin/env bash
# Compila o plugin do PC (Steam, 64 bits). Uso: build_pc.sh [saida.asi]
set -e
R="$(cd "$(dirname "$0")/.." && pwd -W)"; S="${1:-$R/out/BFTG-Online.asi}"
"/c/Program Files/LLVM/bin/clang.exe" --target=x86_64-pc-windows-msvc -shared -O2 -Wall -D_CRT_SECURE_NO_WARNINGS -Xclang --dependent-lib=libcmt -o "$S" "$R/plugin_pc/main.c" -luser32
rm -f "${S%.asi}.lib" "${S%.asi}.exp"; ls -la "$S"
