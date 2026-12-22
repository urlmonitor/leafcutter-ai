"""Exercise the canonical ADR guard on real staged non-main merges.

Every Git read and merge is real in an owned temporary repository. The source
hook runs as a separate process; no exemption helper is mocked. This pins the
file/blob identity rule without exempting a number or excluding a remote ref.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / 'templates/scripts/commit_guardian/check_adr_collision.py'
ADR_DIR = 'docs/architecture/adrs'
IMPORTED = f'{ADR_DIR}/ADR-059-approved-store.md'
BODY = '# ADR-059\nHuman-approved incoming record.\n'


def git(repo, *args):
    """Execute and verify every setup operation in the isolated fixture."""
    result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True,
                            text=True, check=False, timeout=30)
    assert result.returncode == 0, (args, result.stdout, result.stderr)
    return result.stdout.strip()


def write(repo, path, body):
    """Write only fixture data under this test's owned repository."""
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding='utf-8')


@pytest.fixture
def repository(tmp_path):
    """Keep origin/main before the incoming decision-store branch and merge later."""
    git(tmp_path, 'init', '-q', '-b', 'main')
    git(tmp_path, 'config', 'user.email', 'qa@example.test')
    git(tmp_path, 'config', 'user.name', 'Independent QA')
    git(tmp_path, 'config', 'commit.gpgsign', 'false')
    git(tmp_path, 'config', 'core.hooksPath', str(tmp_path / 'empty-hooks'))
    write(tmp_path, f'{ADR_DIR}/README.md', 'Decision records.\n')
    git(tmp_path, 'add', '-A')
    git(tmp_path, 'commit', '-qm', 'base')
    git(tmp_path, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
    git(tmp_path, 'branch', 'feature')
    git(tmp_path, 'checkout', '-qb', 'decision-store')
    write(tmp_path, IMPORTED, BODY)
    git(tmp_path, 'add', '-A')
    git(tmp_path, 'commit', '-qm', 'incoming approved record')
    git(tmp_path, 'update-ref', 'refs/remotes/origin/decision-store', 'HEAD')
    git(tmp_path, 'checkout', '-q', 'feature')
    return tmp_path


def merge(repo):
    """Establish a real MERGE_HEAD and assert the exact staged path/blob identity."""
    git(repo, 'merge', '--no-commit', '--no-ff', 'decision-store')
    assert git(repo, 'rev-parse', 'MERGE_HEAD') == git(repo, 'rev-parse', 'decision-store')
    staged = git(repo, 'diff', '--cached', '--name-only', '--diff-filter=AR').splitlines()
    assert IMPORTED in staged
    assert git(repo, 'rev-parse', ':' + IMPORTED) == git(repo, 'rev-parse', 'MERGE_HEAD:' + IMPORTED)


def run_hook(repo):
    """Call the actual public command, retaining exit status and diagnostics."""
    return subprocess.run([sys.executable, str(HOOK)], cwd=repo, capture_output=True,
                          text=True, check=False, timeout=30)


def blocked(result):
    """A collision must name its contested identifier, not merely crash."""
    assert result.returncode == 1, (result.stdout, result.stderr)
    assert '059' in result.stdout, (result.stdout, result.stderr)


def test_exact_non_main_merge_import_is_not_its_own_collision(repository):
    # covers: GE-122a-1-ii
    # angle: reachability
    # angle: criterion
    merge(repository)
    result = run_hook(repository)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert 'ERROR' not in result.stdout


def test_import_does_not_hide_an_unrelated_remote_claimant(repository):
    # covers: GE-122a-1-ii
    # angle: discrimination
    git(repository, 'checkout', '-qb', 'unrelated', 'main')
    write(repository, f'{ADR_DIR}/ADR-059-unrelated-policy.md', '# Different policy\n')
    git(repository, 'add', '-A')
    git(repository, 'commit', '-qm', 'different remote claim')
    git(repository, 'update-ref', 'refs/remotes/origin/unrelated', 'HEAD')
    git(repository, 'checkout', '-q', 'feature')
    merge(repository)
    blocked(run_hook(repository))


def test_import_does_not_hide_a_duplicate_staged_claimant(repository):
    # covers: GE-122a-1-ii
    # angle: discrimination
    merge(repository)
    write(repository, f'{ADR_DIR}/ADR-059-new-authored.md', '# New claim\n')
    git(repository, 'add', '-A')
    blocked(run_hook(repository))


def test_import_does_not_hide_an_existing_head_claimant(repository):
    # covers: GE-122a-1-ii
    # angle: discrimination
    write(repository, f'{ADR_DIR}/ADR-059-existing-feature.md', '# Existing feature claim\n')
    git(repository, 'add', '-A')
    git(repository, 'commit', '-qm', 'existing feature claim')
    merge(repository)
    blocked(run_hook(repository))


def test_modified_imported_blob_is_not_exempt(repository):
    # covers: GE-122a-1-ii
    # angle: discrimination
    merge(repository)
    write(repository, IMPORTED, BODY + 'Unreviewed change.\n')
    git(repository, 'add', IMPORTED)
    assert git(repository, 'rev-parse', ':' + IMPORTED) != git(repository, 'rev-parse', 'MERGE_HEAD:' + IMPORTED)
    blocked(run_hook(repository))


def test_same_path_on_another_remote_with_different_blob_is_not_exempt(repository):
    # covers: GE-122a-1-ii
    # angle: discrimination
    git(repository, 'checkout', '-qb', 'unrelated', 'main')
    write(repository, IMPORTED, '# A different record at the same path\n')
    git(repository, 'add', '-A')
    git(repository, 'commit', '-qm', 'different remote blob')
    git(repository, 'update-ref', 'refs/remotes/origin/unrelated', 'HEAD')
    git(repository, 'checkout', '-q', 'feature')
    merge(repository)
    blocked(run_hook(repository))


def test_matching_remote_file_without_a_merge_is_still_a_claim(repository):
    # covers: GE-122a-1-ii
    # angle: discrimination
    write(repository, IMPORTED, BODY)
    git(repository, 'add', IMPORTED)
    assert not (repository / '.git/MERGE_HEAD').exists()
    blocked(run_hook(repository))


def test_unreadable_required_ref_remains_fail_closed(repository):
    # covers: GE-122a-1
    # angle: discrimination
    merge(repository)
    git(repository, 'update-ref', '-d', 'refs/remotes/origin/main')
    result = run_hook(repository)
    assert result.returncode == 1
    assert 'could not read' in result.stderr and 'Uniqueness was not established' in result.stderr


def test_invalid_merge_head_cannot_authorize_an_import(repository):
    # covers: GE-122a-1
    # angle: discrimination
    merge(repository)
    (repository / '.git/MERGE_HEAD').write_text('not-a-valid-object\n', encoding='ascii')
    result = run_hook(repository)
    assert result.returncode == 1
    assert 'could not read' in result.stderr and 'Uniqueness was not established' in result.stderr
