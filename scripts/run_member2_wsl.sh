#!/usr/bin/env bash
# Reuse the project-local PySpark download and Linux numerical wheels in WSL.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/.runtime-linux:$PWD/.runtime${PYTHONPATH:+:$PYTHONPATH}"
export PYSPARK_PYTHON=/usr/bin/python3
export SPARK_LOCAL_IP=127.0.0.1
export PYSPARK_SUBMIT_ARGS="--master local[4] --driver-memory 4g --conf spark.sql.shuffle.partitions=8 --conf spark.ui.showConsoleProgress=false pyspark-shell"
if [ "${1:-}" = "--check-env" ]; then
  bash -n "$0"
  python3 -c 'import numpy, scipy, pyspark; print("WSL environment OK:", pyspark.__version__, numpy.__version__, scipy.__version__)'
  exit 0
fi
python3 ml/demand_pipeline.py "$@"
