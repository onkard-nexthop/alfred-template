"""The git variables that point git at a repo. A leaked one sends a test's git command to the wrong repo."""

import os

GIT_VARS = ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")


def clean_env(**extra: str) -> dict[str, str]:
    """A copy of the environment without the git repo variables, plus `extra`."""
    env = {k: v for k, v in os.environ.items() if k not in GIT_VARS}
    env.update(extra)
    return env
