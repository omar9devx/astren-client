#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

echo "⚡ Running AstrenMize Core Self-Test (Java 17)..."
OUT="/tmp/astren_mize_core_classes"
rm -rf "$OUT" && mkdir -p "$OUT"
javac -d "$OUT"   astren-mize/core/src/main/java/com/astrenclient/mize/core/*.java   astren-mize/core/src/test/java/com/astrenclient/mize/core/MizeCoreSelfTest.java
java -cp "$OUT" com.astrenclient.mize.core.MizeCoreSelfTest

if [[ "${1:-}" == "--gradle" ]]; then
  echo "🔨 Building AstrenMize multi-loader JARs via Stonecutter..."
  cd "$ROOT/astren-mize"
  gradle chiseledBuild --parallel --build-cache
fi
echo "✅ AstrenMize verification complete."
