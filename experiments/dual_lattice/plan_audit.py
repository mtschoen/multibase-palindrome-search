"""Plan verification for completion records of the GPU dual-lattice search.

The search is MuditAtrey's certified palindrome search
(https://github.com/MuditAtrey/palindromes-2-10-16, MIT; `dual_build` in engine/src/search.c writes the plans this
module checks). This module adds no search logic: it reads each plan file once, hashes those exact bytes, and runs
the independent verifier (verify_plan.py) on the same bytes, so the recorded hash names precisely what was verified.

A plan is named `<bit length>.plan` inside a plan directory. A missing, unreadable, malformed or unsound plan, or one
whose own `bits` header disagrees with its file name, is a PlanAuditError: no search may use it.
"""

import contextlib
import dataclasses
import hashlib
import pathlib
import tempfile

from experiments.dual_lattice import verify_plan

VERIFIER_NAME = 'experiments.dual_lattice.verify_plan'


class PlanAuditError(Exception):
    """A plan that must not be used for a search."""


@dataclasses.dataclass(frozen=True)
class VerifiedPlan:
    bit_length: int
    sha256: str
    levels_checked: int
    windows_checked: int
    data: bytes = dataclasses.field(default=b'', repr=False, compare=False)   # the verified bytes


def plan_path(plan_directory, bit_length):
    return pathlib.Path(plan_directory) / ('%d.plan' % bit_length)


def sha256_of_bytes(data):
    return hashlib.sha256(data).hexdigest()


def verify_one_plan(plan_directory, bit_length, verifier=verify_plan.verify_plan_bytes):
    """Read the plan once; return a VerifiedPlan whose hash covers exactly the verified bytes."""
    path = plan_path(plan_directory, bit_length)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise PlanAuditError('B=%d: plan %s is missing or unreadable (%s)' % (bit_length, path, error)) from None
    try:
        report = verifier(data)
    except verify_plan.PlanError as error:
        raise PlanAuditError('B=%d: plan %s failed verification: %s' % (bit_length, path, error)) from None
    if report.bit_length != bit_length:
        raise PlanAuditError('B=%d: plan %s describes bit length %d' % (bit_length, path, report.bit_length))
    return VerifiedPlan(bit_length, sha256_of_bytes(data), report.levels_checked, report.windows_checked, data)


def verify_plans(plan_directory, bit_lengths, verifier=verify_plan.verify_plan_bytes):
    """Verify every plan of the bit lengths; all must pass. Returns {bit_length: VerifiedPlan}."""
    return {bits: verify_one_plan(plan_directory, bits, verifier) for bits in bit_lengths}


@contextlib.contextmanager
def private_verified_copy(plan_directory, bit_lengths, verifier=verify_plan.verify_plan_bytes):
    """Verify the plans, then yield (verified, private directory) holding a copy written from the verified bytes.
    A search must read the private copy, so a later change to the shared plan files cannot reach it."""
    verified = verify_plans(plan_directory, bit_lengths, verifier)
    with tempfile.TemporaryDirectory(prefix='verified_plans_') as private:
        for bits, plan in verified.items():
            plan_path(private, bits).write_bytes(plan.data)
        yield verified, pathlib.Path(private)


def confirm_unchanged(plan_directory, verified):
    """Re-hash the plan files; a plan that changed since verification invalidates the run that used it."""
    for bits, plan in sorted(verified.items()):
        path = plan_path(plan_directory, bits)
        try:
            current = sha256_of_bytes(path.read_bytes())
        except OSError as error:
            raise PlanAuditError('B=%d: plan %s vanished after verification (%s)' % (bits, path, error)) from None
        if current != plan.sha256:
            raise PlanAuditError('B=%d: plan %s changed after verification (%s, now %s)'
                                 % (bits, path, plan.sha256, current))


def verification_fields(verified, git_commit):
    """The completion-record fields that name the verified plans and the verifier."""
    return {
        'verified_plan_sha256': {str(bits): plan.sha256 for bits, plan in sorted(verified.items())},
        'plan_verified': {
            'verifier': VERIFIER_NAME, 'git_commit': git_commit,
            'levels_checked': {str(bits): plan.levels_checked for bits, plan in sorted(verified.items())},
            'windows_checked': {str(bits): plan.windows_checked for bits, plan in sorted(verified.items())}}}


def audit_hex_length(plan_directory, hex_length, bit_lengths, git_commit, verifier=verify_plan.verify_plan_bytes):
    """One audit record per bit length for plans stored from an earlier run; a failure is recorded, not raised."""
    records = []
    for bits in bit_lengths:
        record = {'record_type': 'plan_audit', 'hex_length': hex_length, 'bit_length': bits,
                  'verifier': VERIFIER_NAME, 'git_commit': git_commit}
        try:
            plan = verify_one_plan(plan_directory, bits, verifier)
        except PlanAuditError as error:
            record.update({'verified': False, 'error': str(error), 'verified_plan_sha256': None})
        else:
            record.update({'verified': True, 'verified_plan_sha256': plan.sha256,
                           'levels_checked': plan.levels_checked, 'windows_checked': plan.windows_checked})
        records.append(record)
    return records
