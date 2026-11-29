# Release workflow

## Versioning

The version is not written anywhere in the code: [setuptools-scm](https://setuptools-scm.readthedocs.io/) derives it from the git tags when the package is built or installed, and writes it to `dicogis/_version.py` (not versioned), which `dicogis/__about__.py` reads.

- on a tagged commit, the version is the tag: `4.1.0`
- after it, it's a development version of the next patch, with the number of commits since the tag and the commit hash: `4.1.1.dev3+g23e24de` (plus `.dYYYYMMDD` when the working tree has uncommitted changes)

So a development install (`pip install -e .`) keeps the version it had when installed: re-install it to refresh it after new commits or tags. Without git metadata (no `.git` folder, e.g. the Docker build context), the version can be forced with the `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_DICOGIS` environment variable, otherwise it falls back to `0.0.0.dev0`. Source archives downloaded from GitHub carry the version in `.git_archival.txt`, filled by `git archive`.

The documentation shows both the last released version (latest git tag reachable from the built commit) and the documented one (the current version, a development one between two releases).

Tags must be [PEP 440](https://peps.python.org/pep-0440/) versions, without `v` prefix: `4.1.0`, `4.2.0b1` (or `4.2.0-beta1`, normalized as `4.2.0b1`).

## Publish a release

1. Make sure the main branch is up to date and the CI is green
1. Apply an annotated git tag with the version to the commit to release: `git tag -a 4.1.0 {git commit hash} -m "New awesome feature"`
1. Push the tag: `git push origin 4.1.0`

No commit is needed to change the version number.

Pushing the tag triggers the `builder_releaser.yml` workflow. It builds the executables and the Python package (source and wheel distributions), creates the GitHub release with all of them attached, then publishes the Python package to [PyPI](https://pypi.org/project/dicogis/).

Before building, the workflow runs `twine check --strict` on the distributions and checks that the tag matches the built version (compared as PEP 440 versions: `4.0.0-beta9` and `4.0.0b9` are the same version). As the version is derived from the tag, a mismatch means that the tag isn't a PEP 440 version or that the checkout lacks the git history: the jobs building the package need `fetch-depth: 0`.

On a pull request touching `pyproject.toml`, `MANIFEST.in` or the workflow itself, the Python package is built and checked without publishing anything.

## PyPI publication

The publication relies on [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) (OpenID Connect): no API token is stored in the repository.

One-time setup, before the first release:

1. On PyPI, in the account's [publishing settings](https://pypi.org/manage/account/publishing/), add a _pending publisher_ with the project name `dicogis`, the owner `Guts`, the repository `DicoGIS`, the workflow `builder_releaser.yml` and the environment `pypi`
1. On GitHub, in the repository settings, create an environment named `pypi` (optionally with required reviewers, to confirm each publication)

The first successful publication turns the pending publisher into a regular one.

> A version can be published only once on PyPI: even deleted, a file can't be uploaded again under the same name, so moving the tag and re-running the workflow doesn't fix a faulty release. [Yank it](https://docs.pypi.org/project-management/yanking/) and publish a new version.

## Unpublish a tag

```sh
git tag -d old
git push origin :refs/tags/old
git push --tags
```

## Manual upload to PyPi

> This method requires an API token on PyPi

If the CI/CD fails for any reason, here comes the manual procedure:

1. Install required packages:

    ```sh
    python -m pip install -U build twine
    ```

1. Clean previous builds and build package artifacts (source and wheel distributions, in `dist/`):

    ```sh
    rm -rf dist/
    python -m build
    ```

1. Check built artifacts:

    ```sh
    twine check --strict dist/*
    ```

1. Upload built artifacts to PyPi:

    ```sh
    twine upload -u __token__ dist/*
    ```
