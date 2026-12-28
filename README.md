# Software Commons License Index

License Index supplies versioned observations, license text references, questions, relationships and composition constraints. [License Tools](https://github.com/software-commons/license-tools) provides search, comparison, adaptive selection, drafting and installation. [Commons Engine](https://github.com/software-commons/commons-engine) reads the common dataset using only Python.

**Development candidate.** The selected inputs for `0.2.107-rc2` cover 825 entities, including 543 active license editions. The 33 questions yield 17,919 assessed cells. A recorded finding can be unresolved, conditional or silent. Neither a catalog entry nor a text match establishes a right to use a work. See [research status](docs/RESEARCH_STATUS.md) for the evidence boundary.

## Use an existing dataset

With the pinned engine installed, read a locally supplied `knowledge.zip` without installing the Index or an application.

```python
from commons_engine import Engine

edition = Engine.open("knowledge.zip")
print(edition.describe()["operations"])
result = edition.run("compare", left="MIT", right="Apache-2.0")
print(result["identity"], result["status"])
print(result["value"]["state.patent_grant"])
```

Use `Engine.open(path, sha256=expected_document_digest)` with the canonical document digest from a separately verified inventory. The ZIP has a separate file digest. Dataset contents cannot grant themselves approval. For the conditions behind a state, inspect the attached scoped evidence. See the [data and operation guide](docs/KNOWLEDGE.md).

To build the portable application from this dataset, install License Tools and run `license-tools --dataset knowledge.zip bundle portable.zip`. For guided selection against a current validated checkout use `license-tools --root PATH_TO_INDEX choose --policy PATH_TO_POLICY`. The [migration table](docs/CLI.md) maps existing commands and their data sources.

## Development

Use Python 3.11 or later, Git and a clean virtual environment. CI uses Python 3.12. Start in a full checkout of the candidate revision. The example uses a POSIX shell and separate sibling directories. On Windows use `.venv\Scripts\Activate.ps1` and the equivalent Git commands. Use a short path with long filenames enabled for the retained research tree.

```sh
git clone https://github.com/software-commons/commons-engine.git ../commons-engine
git -C ../commons-engine checkout --detach 952e8911911aaa45cebe2c49ef5007d22978e91f
git clone https://github.com/software-commons/.github.git ../policy
git -C ../policy checkout --detach 71bd4a3e651253ede1e4506e4db6781043ff4837
git -C ../policy worktree add --detach ../policy-sces-v1.0 ab26f278422772f2d9e5d4dd016407d14372a710
git -C ../policy worktree add --detach ../action-policy 352adb420c9ab828152de38b939b110aaab925ad
python -m venv .venv
. .venv/bin/activate
python -I -m pip install -r ../policy/tools/sces/requirements.txt setuptools==80.9.0 wheel==0.45.1
python -I -m pip install --no-index --no-build-isolation --no-deps ../commons-engine
python -I -B tools/run_isolated.py tests
python -I -B tools/run_isolated.py index show MIT
```

For disconnected preparation supply the pinned build and validation wheels with `--no-index --find-links PATH_TO_WHEELS`. Build the independently installable adapter with `python -I -m pip wheel --no-index --no-build-isolation --no-deps . -w ../wheels`. Install its wheel alongside the matching interpreter. To use `license-data --root PATH validate --schema`, install the schema extra with `python -I -m pip install --no-index --find-links PATH_TO_WHEELS "software-commons-license-index[schema]==1.0.0.dev6"`. Include the pinned policy requirements in the wheel directory. The adapter contains code, profiles and schemas. The evidence tree is a separate input.

## Build and check the dataset

Use a clean checkout and a fresh output directory. These commands evaluate the pinned selection, write an inert ZIP and run the reviewed organization validator. Release staging independently repeats the build, checks byte equality, and exercises both outputs. Reusing verified inputs for the optional development archive is limited to this invocation.

```sh
python -I -B tools/run_isolated.py index knowledge ../knowledge.zip --policy ../policy --also-development ../development.zip
python -I -B ../action-policy/tools/qualification/knowledge.py ../knowledge.zip knowledge/cases.json --index . --report-sha256 06470c9bdf68a5e78630fba9c45e0ed3167475400087f808102131ae9e0ff43c
```

`development.zip` includes maintenance code and needs Commons Engine. `knowledge.zip` contains data only. Both remain development artifacts. The [release procedure](docs/PUBLICATION.md) requires separate history, source, rights, staging, independent review and authorization checks. A local build does not issue a release or refresh an expired observation.

## Contribute

Start with [AGENTS.md](AGENTS.md), the [scope](docs/SCOPE.md) and [maintenance instructions](docs/MAINTENANCE.md). For new knowledge follow [profile qualification](docs/PROFILE_QUALIFICATION.md) and [adaptive catalog maintenance](docs/ADAPTIVE_LICENSING.md). Record primary evidence and challenge scope independently. Add regression fixtures, update the operational review record and submit through the [protected gate](docs/CODEX_GATE.md). Preserve frozen source and release bytes.

[Apache License 2.0](LICENSE) applies to project code under its terms. Upstream texts, publisher data and source evidence retain their own rights and restrictions. Consult the specific source records and [predecessor assessment](research/sources/predecessor-assessment.md) before redistribution.
