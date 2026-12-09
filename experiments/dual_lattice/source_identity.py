"""Source identity of the dual-lattice search programs: one SHA-256 over the exact files a build compiles.

The programs port MuditAtrey's certified search (https://github.com/MuditAtrey/palindromes-2-10-16, MIT) in src/dual.
The audit build targets (`sh build.sh audit`, `.\\build_cuda.bat audit`) stamp this identity into the binary with
-DDUAL_SOURCE_IDENTITY=<hex>, and the binary prints it with --build-identity. enumeration_audit and the native tests
recompute it from the working tree and refuse a binary whose stamp differs, so an audit record names sources the
binary was really built from.

Identity: SHA-256 over, for each file in sorted repository-relative path order, the path (POSIX separators), a NUL
byte, the hex SHA-256 of the file's bytes and a newline. The files are the engine's translation units plus every
header in src/dual (*.h and *.cuh), so an edit to any header the build can include changes the identity.

Usage: python -B -m experiments.dual_lattice.source_identity cpu|gpu
"""

import hashlib
import pathlib
import sys

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
SHARED_UNITS = ['src/dual/search_cpu.c', 'src/dual/plan.c', 'src/dual/plan_load.c', 'src/dual/audit.c']
UNITS = {'cpu': ['src/tripal_dual_cpu.c', *SHARED_UNITS],
         'gpu': ['src/tripal_dual_cuda.cu', 'src/dual/frontier.c', *SHARED_UNITS]}
UNSTAMPED = 'unstamped'


def source_files(engine, root=REPOSITORY_ROOT):
    root = pathlib.Path(root)
    headers = [path.relative_to(root).as_posix() for pattern in ('*.h', '*.cuh')
               for path in (root / 'src' / 'dual').glob(pattern)]
    return sorted(set(UNITS[engine]) | set(headers))


def source_identity(engine, root=REPOSITORY_ROOT):
    digest = hashlib.sha256()
    for relative in source_files(engine, root):
        content = (pathlib.Path(root) / relative).read_bytes()
        digest.update(relative.encode() + b'\0' + hashlib.sha256(content).hexdigest().encode() + b'\n')
    return digest.hexdigest()


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1 or arguments[0] not in UNITS:
        print('usage: python -B -m experiments.dual_lattice.source_identity cpu|gpu', file=sys.stderr)
        return 2
    print(source_identity(arguments[0]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
