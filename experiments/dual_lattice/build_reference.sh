#!/usr/bin/env bash
# Builds MuditAtrey's reference engine (FLINT build) under ignored bin/reference/.
set -euo pipefail

readonly REFERENCE_URL="https://github.com/MuditAtrey/palindromes-2-10-16"
readonly REFERENCE_SHA="c3e1f1a0b2fdf77c8972004fd220c7f4e1ccca21"

if [ "$(uname -s)" != "Linux" ]; then
    echo "build_reference.sh must run under Linux (use WSL)." >&2
    exit 1
fi

script_directory="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repository_root="$(cd "${script_directory}/../.." && pwd)"
reference_directory="${repository_root}/bin/reference/palindromes-2-10-16"
engine_directory="${reference_directory}/engine"

if [ ! -f /usr/include/flint/fmpz_lll.h ]; then
    install_command="apt-get install -y libflint-dev libgmp-dev libmpfr-dev build-essential"
    if ! sudo -n true 2>/dev/null; then
        echo "FLINT headers are missing and passwordless sudo is unavailable. Run:" >&2
        echo "  sudo ${install_command}" >&2
        exit 1
    fi
    sudo -n apt-get update
    sudo -n ${install_command}
fi

if [ ! -d "${reference_directory}/.git" ]; then
    mkdir -p "$(dirname "${reference_directory}")"
    git clone "${REFERENCE_URL}" "${reference_directory}"
fi

git -C "${reference_directory}" checkout --quiet "${REFERENCE_SHA}"
actual_sha="$(git -C "${reference_directory}" rev-parse HEAD)"
if [ "${actual_sha}" != "${REFERENCE_SHA}" ]; then
    echo "Reference checkout is ${actual_sha}, expected ${REFERENCE_SHA}." >&2
    exit 1
fi

# His Makefile builds with -std=c11, which hides posix_memalign on glibc; define
# the feature macro on the command line instead of editing his source.
make -C "${engine_directory}" native \
    NATIVE_FLAGS="-march=native -funroll-loops -D_GNU_SOURCE"

probe_output="$(cd "${engine_directory}" && TP_DUAL=1 ./tripal hexdfs --hex-from 30 --hex-to 30 --r5 0 --threads 2 2>&1 || true)"
if printf '%s' "${probe_output}" | grep -q -- "--dual needs a FLINT build"; then
    echo "Built binary lacks FLINT support." >&2
    exit 1
fi

flint_version="$(grep -m1 -E '^#define FLINT_VERSION' /usr/include/flint/flint.h | sed -E 's/.*"([^"]+)".*/\1/')"
echo "reference engine ready: ${engine_directory}/tripal (FLINT ${flint_version:-unknown})"
