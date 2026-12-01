from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from pl_vendor.release import ReleaseOptions, build_release


REPOSITORY = Path(__file__).resolve().parents[2]


def run_git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def commit(repository: Path, message: str) -> None:
    run_git(repository, "add", ".")
    run_git(
        repository,
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release-test@example.invalid",
        "commit",
        "-m",
        message,
    )


@pytest.mark.parametrize("existing_release", [False, True])
def test_release_configuration_builds_root_level_element(
    tmp_path: Path, existing_release: bool
):
    repository = tmp_path / "release-repository"
    repository.mkdir()
    run_git(repository, "init", "-b", "main")
    for file_name in ("LICENSE", "README.md", "release.toml"):
        shutil.copy2(REPOSITORY / file_name, repository / file_name)

    previous = None
    if existing_release:
        legacy_element = repository / "elements" / "pl-media-player"
        legacy_element.mkdir(parents=True)
        (legacy_element / "info.json").write_text('{"controller":"pl-media-player.py"}')
        (legacy_element / "pl-media-player.py").write_text(
            "# Legacy media controller\n"
        )
        (legacy_element / "pl-media-player.mustache").write_text(
            "<video controls></video>\n"
        )
        config_path = repository / "release.toml"
        config_path.write_text(
            config_path.read_text().replace(
                "elements/pl-audio-player", "elements/pl-media-player"
            )
        )
        commit(repository, "Legacy media release inputs")
        legacy_release = build_release(repository, ReleaseOptions())
        previous = legacy_release.commit
        shutil.rmtree(legacy_element)

    element_destination = repository / "elements" / "pl-audio-player"
    element_destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        REPOSITORY / "elements" / "pl-audio-player",
        element_destination,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy2(REPOSITORY / "release.toml", repository / "release.toml")
    commit(repository, "Audio-only release inputs")

    result = build_release(repository, ReleaseOptions(dry_run=True))
    released_files = run_git(repository, "ls-tree", "-r", "--name-only", result.tree)

    assert result.source_branch == "main"
    assert result.target_branch == "release"
    assert result.status == ("updated" if existing_release else "created")
    assert result.previous == previous
    assert result.dry_run
    assert released_files.splitlines() == [
        "LICENSE",
        "README.md",
        "info.json",
        "pl-audio-player.css",
        "pl-audio-player.js",
        "pl-audio-player.mustache",
        "pl-audio-player.py",
        "schema.json",
        "schemas/pl-audio-player.json",
        "test_pl_audio_player.py",
    ]

    if existing_release:
        assert run_git(repository, "rev-parse", "release") == previous
    else:
        assert not run_git(repository, "branch", "--list", "release")

    # A real build in this disposable repository must replace the legacy tree.
    built = build_release(repository, ReleaseOptions())
    assert built.tree == result.tree
    assert (
        run_git(repository, "ls-tree", "-r", "--name-only", "release") == released_files
    )
    released_info = run_git(repository, "show", "release:info.json")
    released_template = run_git(repository, "show", "release:pl-audio-player.mustache")
    assert '"pl-audio-player.py"' in released_info
    assert "<audio" in released_template
    assert "<video" not in released_template
    assert "<iframe" not in released_template
