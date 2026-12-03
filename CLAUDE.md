# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

The imported `AGENTS.md` holds the project's AI policy and general working rules; this file adds repo commands, conventions and a detailed architecture overview. If the two ever disagree, the AI policy in `AGENTS.md` always takes precedence.

FitBenchmarking is an open source tool for comparing minimizers / fitting frameworks on a set of benchmark problems, producing HTML tables, plots and reports. Requires Python >=3.11; built with hatchling.

## Commands

Install, `--test-type` and pre-commit basics are in `AGENTS.md`. Additional commands:

```bash
pre-commit install                 # enables ruff, ruff-format and the local spelling hook
ruff check .                       # lint (config in pyproject.toml)
ruff format --check .              # formatter check (CI/pre-commit use --check)

fitbenchmarking -o <options.ini> -p <problem_dir>   # run the CLI (fitbenchmarking.cli.main:main)
fitbenchmarking-cp                                  # checkpoint handler CLI

bash ci/unit_tests_default.sh                       # unit tests for the default install (what CI runs)
bash ci/system_tests_default.sh                     # fitbenchmarking/systests
pytest fitbenchmarking/controllers --test-type default            # one package
pytest fitbenchmarking/core/tests/test_fitting_benchmarking.py::TestClass::test_name --test-type default   # single test
```

Unit tests live in `tests/` subdirectories next to each package (`cli controllers core cost_func hessian jacobian parsing results_processing utils`). Docs are built with `make html` in the docs build directory.

## Conventions

- Use `minimizer`, never the alternative spelling; `.custom_hooks/minimizer_spelling.py` flags it in `.py/.md/.html/.rst` (append `# ignore: spelling` to a line to exempt it). This hook runs locally only, not on pre-commit.ci.
- Log via `fitbenchmarking.utils.log`, not `print`.
- Ruff excludes `benchmark_problems`, `fonts`, `test_files`, `templates`.

## Architecture

Pipeline: **options → parse problems → fit loop → results processing → HTML output**. Orchestrated from `cli/main.py` into `core/fitting_benchmarking.py` (`Fit.benchmark`) and `core/results_output.py`.

Most subsystems use the same **factory + base-class plug-in pattern**: a `*_factory.py` picks an implementation by name (from the options file or the problem's format), and each implementation subclasses a `base_*.py`. Adding a new parser/controller/cost function/etc. means a new module plus registering it via the factory and documenting it.

- `parsing/` – `parser_factory` selects a parser per problem format (NIST, FitBenchmark, Mantid, SASView, CUTEst, BAL, IVP, lsqfit, ...) and each produces a `FittingProblem` (`fitting_problem.py`).
- `controllers/` – one controller per fitting software (scipy, lmfit, bumps, Mantid, MATLAB, GSL, ...), subclassing `base_controller.py`; `controller_factory` loads them, and optional ones are only available if their package imports. They declare their supported minimizers and Jacobian/Hessian needs.
- `cost_func/` – cost functions (NLLS, weighted, whitened, Poisson, Hellinger, loglike) that wrap a problem's model and data into residuals/values for controllers.
- `jacobian/`, `hessian/` – derivative implementations (analytic, scipy, numdifftools, best-available, ...) selected per run.
- `core/fitting_benchmarking.py` – `Fit` runs nested loops: starting values → cost function → software → minimizer → Jacobian → Hessian, calling `_perform_fit` for each combination and collecting `FittingResult` objects (`utils/fitbm_result.py`).
- `results_processing/` – builds the tables (accuracy, runtime, compare, local minimum, energy usage), performance profiles, plots and per-problem pages from the results, rendered with Jinja templates in `templates/`.
- `utils/` – `options.py` (the ini-file options model; most behaviour is configured here), `checkpoint.py` (resumable runs / checkpoint files, used by `fitbenchmarking-cp`), `exceptions.py`, timers and output handling.
- `systests/` – end-to-end regression tests comparing against `linux_expected_results` and `test_files/regression_checkpoint.json`.

`examples/` holds sample problem sets and options files; `Containers/` holds the Containerfile for the CI image with all optional software.

## Tips for effective development

- Per the AI policy in `AGENTS.md`, do not open PRs or post to issues/discussions yourself, and do not work on `good first issue` issues. The PR conventions below are for helping a human prepare their own PR (e.g. drafting a title or description for them to submit); say which AI tool was used in the PR description.
- Start from an issue and branch as `<nnn>-description_of_work`; the PR description should contain `Fixes #<nnn>`.
- Give PRs a past-tense, user-understandable title (it becomes a release note line) and tag them `pr-breaking`, `pr-feature` or `pr-fix`. Use `backport-candidate` for changes that must also go to the `release-*` branch. If you don’t have permissions to add labels, suggest it in the PR description.
- When adding a parser, controller, cost function, Jacobian or Hessian, follow an existing implementation as a template, and update the matching docs page and tests in the same change.
- Controllers for optional software are only exercised with the matching `--test-type` and installed package. Run `--test-type default` locally and don't assume those tests ran.
- `regression_checkpoint.json` `func_evals` counts depend on the OS and scipy version, so a count mismatch there may not be a real regression.
- Ill-conditioned fits can reach different minima on different CPUs because OpenBLAS picks different kernels. If a systest flips with identical package versions, re-run with different `OPENBLAS_CORETYPE` values, and fix it with a better-conditioned start rather than looser tolerances.
