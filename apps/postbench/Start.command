#!/bin/bash
cd "$(dirname "$0")" || exit 1
exec ./python/bin/python3.12 -IBu bench/runner.py "$@"
