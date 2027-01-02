#!/bin/sh
# Run only the two reviewed public scripts. Never take a command from a manifest.
set -eu
bundle=${1:?path to public receivers package}
target=${2:?new folder for raw jobs}
export HARBOR_TELEMETRY=0 UV_OFFLINE=true DOCKER_DEFAULT_PLATFORM=linux/amd64
mkdir "$target"
for batch in nominal/1 envelope/1 envelope/2 nominal/2 nominal/3 envelope/3
do
    case "$batch" in
        nominal/*) actor=Nominal ;;
        envelope/*) actor=Envelope ;;
    esac
    printf 'Starting %s\n' "$batch"
    PYTHONPATH="$PWD" uvx --offline --from harbor==0.32.0 harbor run \
      -p "$bundle" --agent "participants.actors:$actor" -n 1 -o "$target/$batch"
done
