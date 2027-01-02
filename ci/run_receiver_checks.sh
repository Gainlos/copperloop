#!/bin/sh
# Fixed offline script actors. No user-provided code or agents.
set -eu
bundle=${1:?path to public receivers package}
target=${2:?new folder for raw jobs}
export HARBOR_TELEMETRY=0 UV_OFFLINE=true DOCKER_DEFAULT_PLATFORM=linux/amd64
mkdir "$target"
for batch in typical/1 observe/1 respond/1 respond/2 observe/2 typical/2 typical/3 observe/3 respond/3
do
    case "$batch" in
        typical/*) actor=Typical ;;
        observe/*) actor=Observe ;;
        respond/*) actor=Respond ;;
    esac
    printf 'Starting %s\n' "$batch"
    PYTHONPATH="$PWD" uvx --offline --from harbor==0.32.0 harbor run \
      -p "$bundle" --agent "participants.reviewers:$actor" -n 1 -o "$target/$batch"
done
