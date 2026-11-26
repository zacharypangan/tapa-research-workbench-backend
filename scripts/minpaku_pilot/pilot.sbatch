#!/usr/bin/env bash
# Mirrors the existing personal gpu-python allocation; no permanent service.
#SBATCH --job-name=stling-model-pilot
#SBATCH --partition=gpu
#SBATCH --gres=gpu:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=02:00:00
# Five minutes before the limit: the worker stops claiming and finishes in-flight tasks.
#SBATCH --signal=B:USR1@300
set -euo pipefail
umask 077
usage='Usage: sbatch pilot.sbatch SCRIPT_DIRECTORY PROJECT_DIRECTORY provision|check|serve|worker [PRIVATE_CONFIG [WORKER_OPTIONS...]]'
if (( $# < 3 )); then
    echo "$usage" >&2
    exit 2
fi
script_directory=$1 project_directory=$2 mode=$3
shift 3
extra=()
if [[ "$mode" == worker ]]; then
    if (( $# < 1 )); then
        echo 'Worker mode requires the private configuration path' >&2
        exit 2
    fi
    # Options such as --slots 2 are validated by run_pilot.py; the path is never a token.
    extra=(--worker-config "$@")
elif (( $# != 0 )); then
    echo 'Only worker mode accepts a configuration path and options' >&2
    exit 2
fi
exec /home/zachary/.conda/envs/zac-research/bin/python \
    "$script_directory/run_pilot.py" --project "$project_directory" --mode "$mode" "${extra[@]}"
