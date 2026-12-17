import pytest

from nexus_deobfuscator.errors import RecoveryError
from nexus_deobfuscator.verifier import compare_logs, differential_check, run_logged


pytest.importorskip('lupa')


def check(reference, candidate, **kwargs):
    return differential_check(reference, candidate, seeds=(1,), dev_flags=(True,), **kwargs)[0][1]


def test_results_include_values_and_trailing_nil():
    assert not check('return 1', 'return 2').ok
    assert not check('return 100000000001', 'return 100000000002').ok
    assert not check('return 1', 'return 1, nil').ok
    assert check('return table.pack(1, nil)', 'return 1, nil', packed_reference=True).ok


def test_binary_and_multiline_events():
    assert not check('print(string.char(255))', 'print(string.char(254))').ok
    assert len(run_logged(r'print("a\nb")')) == 2
    report = check(r'error("a\nBUDGET\nb")', r'error("a\nBUDGET\nc")')
    assert not report.reference_exhausted and not report.ok


def test_budget_must_cover_at_least_one_hook():
    with pytest.raises(RecoveryError, match='budget'):
        run_logged('return 1', budget=0)


def test_empty_prefix_cannot_pass_verification():
    for candidate in ('return 1', 'while true do end'):
        report = check('while true do end', candidate, budget=1000)
        assert report.reference_exhausted and not report.ok


def test_invalid_source_reports_recovery_error():
    with pytest.raises(RecoveryError, match='could not load'):
        run_logged('return )')


def test_prefix_match_requires_every_reference_event():
    assert not compare_logs(['a', 'b', 'BUDGET'], ['a', 'BUDGET']).ok
    assert compare_logs(['a', 'BUDGET'], ['a', 'b', 'BUDGET']).ok
