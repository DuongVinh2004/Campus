#!/usr/bin/env bash
# Render every diagram (*.puml) to ../figures/<name>.png. Usage: bash render.sh [name ...]
set -euo pipefail
cd "$(dirname "$0")"
export GRAPHVIZ_DOT="E:/thesis-tools/Graphviz/bin/dot.exe"
names=("$@")
if [ ${#names[@]} -eq 0 ]; then names=($(ls *.puml | sed 's/\.puml$//')); fi
files=()
for n in "${names[@]}"; do files+=("$n.puml"); done
java -Djava.awt.headless=true -jar E:/thesis-tools/plantuml.jar -charset UTF-8 -tpng -o ../figures "${files[@]}"
for n in "${names[@]}"; do echo "rendered figures/$n.png"; done
