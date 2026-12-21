#!/bin/sh
set -eu

if ! command -v wizcli >/dev/null 2>&1; then
    echo "Install the organisation-approved Wiz CLI and add it to PATH." >&2
    exit 1
fi

: "${WIZ_PROJECT:?Set WIZ_PROJECT to the project used by CI.}"

case "${WIZ_PUBLISH:-0}" in
    0) set -- "$@" --no-publish ;;
    1) ;;
    *) echo "WIZ_PUBLISH must be 0 or 1." >&2; exit 1 ;;
esac

mode=${1:-}
if [ "$#" -gt 0 ]; then
    shift
fi
case "$mode" in
    dir)
        path=${WIZ_SCAN_PATH:-.}
        if [ ! -d "$path" ]; then
            echo "Scan directory does not exist: $path" >&2
            exit 1
        fi
        exec wizcli scan dir --project "$WIZ_PROJECT" "$@" "$path"
        ;;
    image)
        : "${WIZ_IMAGE:?Set WIZ_IMAGE to a locally built image and tag.}"
        exec wizcli scan container-image --project "$WIZ_PROJECT" "$@" "$WIZ_IMAGE"
        ;;
    *) echo "Usage: sh tools/security-scan.sh {dir|image}" >&2; exit 1 ;;
esac
