#!/bin/sh
cd "$(dirname "$0")" && RT_GPU_WAIT=0 exec python3 -B serve.py
