#!/bin/sh
set -eu

root=$(CDPATH= cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -f "$tmp/wizcli" "$tmp/args" "$tmp/output"; rmdir "$tmp"' EXIT

cat > "$tmp/wizcli" <<'EOF'
#!/bin/sh
printf '%s\n' "$@" > "$WIZ_TEST_LOG"
exit "${WIZ_TEST_EXIT:-0}"
EOF
chmod +x "$tmp/wizcli"
export PATH="$tmp:$PATH" WIZ_TEST_LOG="$tmp/args"
export WIZ_PROJECT="test project"
unset WIZ_IMAGE WIZ_SCAN_PATH WIZ_PUBLISH WIZ_TEST_EXIT

make -s -C "$root" security-scan
printf '%s\n' scan dir --project 'test project' --no-publish . > "$tmp/output"
cmp "$tmp/output" "$tmp/args"

WIZ_SCAN_PATH="$root" WIZ_PUBLISH=1 make -s -C "$root" security-scan
printf '%s\n' scan dir --project 'test project' "$root" > "$tmp/output"
cmp "$tmp/output" "$tmp/args"

WIZ_IMAGE='example:test' make -s -C "$root" security-scan-image
printf '%s\n' scan container-image --project 'test project' --no-publish 'example:test' > "$tmp/output"
cmp "$tmp/output" "$tmp/args"

if WIZ_TEST_EXIT=4 make -s -C "$root" security-scan > "$tmp/output" 2>&1; then
    echo "Expected scan failures to fail make." >&2
    exit 1
fi
if WIZ_PUBLISH=invalid make -s -C "$root" security-scan > "$tmp/output" 2>&1; then
    echo "Expected invalid WIZ_PUBLISH to fail." >&2
    exit 1
fi
if WIZ_SCAN_PATH="$tmp/missing" make -s -C "$root" security-scan > "$tmp/output" 2>&1; then
    echo "Expected a missing directory to fail." >&2
    exit 1
fi
if make -s -C "$root" security-scan-image > "$tmp/output" 2>&1; then
    echo "Expected a missing image to fail." >&2
    exit 1
fi
if WIZ_PROJECT= make -s -C "$root" security-scan > "$tmp/output" 2>&1; then
    echo "Expected a missing project to fail." >&2
    exit 1
fi
if PATH="$tmp/missing" /bin/sh "$root/tools/security-scan.sh" dir > "$tmp/output" 2>&1; then
    echo "Expected a missing Wiz CLI to fail." >&2
    exit 1
fi
echo "Security scan wrapper tests passed."
