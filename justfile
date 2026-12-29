set shell := ["bash", "-euo", "pipefail", "-c"]

# show the task surface
default:
    @just --list

# install toolchain and dependencies into the repo-local environment
setup:
    uv sync --all-extras --locked
    uv run --locked pre-commit install
    uv run --locked pre-commit install --hook-type commit-msg

# Prepare locked development dependencies for Cursor Cloud.
[group('dev')]
cloud-bootstrap:
    uv sync --all-extras --locked --python 3.14 --managed-python --compile-bytecode

# format code in place
[group('check')]
fmt:
    uv run --locked ruff check --fix custom_components scripts tests
    uv run --locked ruff format custom_components scripts tests
    just --fmt

# verify formatting without mutating
[group('check')]
[no-exit-message]
fmt-check:
    uv run --locked ruff format --check custom_components scripts tests
    just --fmt --check

# run static analysis
[group('check')]
[no-exit-message]
lint:
    uv run --locked ruff check custom_components scripts tests
    uv run --locked ast-grep scan custom_components
    uv run --locked bandit -r custom_components

# run ty type checking
[group('check')]
[no-exit-message]
typecheck:
    uv run --locked ty check custom_components scripts tests

# run the test suite, optionally filtered with `filter=...`
[group('check')]
[no-exit-message]
[positional-arguments]
test filter="":
    #!/usr/bin/env bash
    set -euo pipefail
    uv run --locked ast-grep test
    filter="${1#filter=}"
    if [ -n "$filter" ]; then
        uv run --locked pytest --no-cov -k "$filter" -vv
    else
        uv run --locked pytest -vv
    fi

# run the CI docs check (page kinds, links and docs.toml navigation) using the pin in .github/workflows/tests.yml
[group('check')]
[no-exit-message]
docs-check:
    #!/usr/bin/env bash
    set -euo pipefail
    pin="$(sed -nE "s|^[[:space:]]*(-[[:space:]]*)?uses:[[:space:]]*['\"]?rknightion/[.]github/[.]github/actions/docs-check@([0-9A-Za-z._-]+).*|\2|p" .github/workflows/tests.yml | head -n1 || true)"
    if [ -z "$pin" ]; then
        echo "docs-check: no docs-check pin found in .github/workflows/tests.yml" >&2
        exit 1
    fi
    (
        cache_dir="${UV_CACHE_DIR:-}"
        for name in "${!UV_@}"; do unset "$name"; done
        if [ -n "$cache_dir" ]; then export UV_CACHE_DIR="$cache_dir"; fi
        exec uv run --no-config --quiet "https://raw.githubusercontent.com/rknightion/.github/${pin}/.github/actions/docs-check/docs_check.py"
    )

# run the full local gate
[group('check')]
check: fmt-check lint typecheck test docs-check

# update locked dependencies
[group('check')]
deps-update:
    uv lock --upgrade

# regenerate entity documentation from code
[group('gen')]
docgen:
    uv run --locked python scripts/generate_docs.py

# start a local Home Assistant instance for manual testing
[group('dev')]
run:
    ./scripts/develop

# build a distributable integration zip
[group('build')]
build:
    rm -rf dist/
    mkdir -p dist/
    cd custom_components/autopi && zip -r ../../dist/autopi.zip ./ -x "*.pyc" "__pycache__/*" "*/__pycache__/*" ".DS_Store" "*/.DS_Store"

# remove build artifacts and caches
[confirm('remove build/dist/coverage/cache artifacts?')]
[group('dev')]
clean:
    rm -rf build/ dist/ *.egg-info .coverage htmlcov/ .pytest_cache/ .ruff_cache/ coverage.xml bandit-report.json
    find . -type d -name "__pycache__" -exec rm -rf {} +

# GitHub issues and the rknightion Project; maintainers only (needs the tracker tools and credentials)
[group('tracker')]
[positional-arguments]
tracker *args:
    #!/usr/bin/env bash
    set -euo pipefail
    export TRACKER_REPO=rknightion/autopi-ha TRACKER_PROJECT_OWNER=rknightion TRACKER_PROJECT=7
    export TRACKER_ISSUE_IDENTITY=app TRACKER_PROJECT_IDENTITY=user
    exec tracker-with-token "$@"

# print the issue a legacy board id (APH-0001) became
[group('tracker')]
issue id:
    TRACKER_REPO=rknightion/autopi-ha tracker legacy {{ quote(id) }}
