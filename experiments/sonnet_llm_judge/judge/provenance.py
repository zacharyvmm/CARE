"""Integrity checks before execution and provenance/validation records written after it."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version

from . import evaluation
from .baseline import BASELINE_EXPERIMENT, corpora, sources
from .configuration import EXPERIMENT, REPOSITORY

KEY_PACKAGES = ["pandas", "pyarrow", "numpy", "scipy", "statsmodels", "PyYAML", "matplotlib"]


class RunRecord:
    """Checks environment/baseline integrity, runs unit tests, and exports results + provenance."""

    def __init__(self, configuration):
        self.configuration = configuration
        self.environment = None
        self.unit_tests = None

    def check_environment(self):
        """Verify `care/` matches the release commit and check package versions against the baseline lockfile."""
        release = self.configuration["baseline"]["care_release_commit"]
        differs = _git("diff", "--stat", release, "--", "care/")
        uncommitted = _git("status", "--porcelain", "--", "care/")
        assert not differs and not uncommitted, "care/ differs from the release commit"
        print(f"✓ care/ identical to release {release}")

        installed = {package: _installed_version(package) for package in KEY_PACKAGES}
        locked = _locked_versions()
        mismatches = {
            package: (found, locked[package])
            for package, found in installed.items()
            if package in locked and found != locked[package]
        }
        print(
            "✓ package versions match the baseline lockfile"
            if not mismatches
            else f"⚠ versions differ from lockfile: {mismatches}"
        )
        self.environment = dict(
            python=platform.python_version(),
            platform=platform.platform(),
            machine=platform.machine(),
            cpu_count=os.cpu_count(),
            packages=installed,
            lockfile_mismatches=mismatches,
            repo_head=_git("rev-parse", "HEAD"),
            uncommitted_changes=bool(_git("status", "--porcelain", "--", os.path.relpath(EXPERIMENT, REPOSITORY))),
        )

    def run_unit_tests(self):
        """Run this experiment's unit test suite."""
        command = [sys.executable, "-m", "pytest", "-q", "--color=no", "-p", "no:cacheprovider", "tests"]
        finished = subprocess.run(command, cwd=EXPERIMENT, text=True, capture_output=True)
        assert finished.returncode == 0, "unit tests failed:\n" + finished.stdout[-2000:] + finished.stderr[-1000:]
        self.unit_tests = finished.stdout.strip().splitlines()[-1]
        print("✓ unit tests:", self.unit_tests)

    def write_results(self, analysis, report):
        """Export every Parquet table, report.md, provenance.json, and validation.json."""
        output = self.configuration.output_directory
        written = [os.path.join(output, "observations.parquet")]
        for name, table in analysis.tables().items():
            path = os.path.join(output, f"{name}.parquet")
            table.to_parquet(path, index=False)
            written.append(path)
        report_path = os.path.join(output, "report.md")
        with open(report_path, "w", encoding="utf-8") as file:
            file.write(report.markdown())
        self._write_json("provenance.json", self._provenance(analysis, written))
        self._write_json("validation.json", self._validation(analysis))
        relative = os.path.relpath(output, EXPERIMENT)
        print(f"✓ wrote {len(written)} tables, report.md, provenance.json and validation.json to {relative}/")

    def _provenance(self, analysis, written):
        configuration, splits = self.configuration, analysis.splits
        return dict(
            generated_utc=_utc_now(),
            mode=configuration.mode,
            run_label=configuration.run_label,
            protocol_version=configuration["protocol_version"],
            protocol_sha256=_sha256("PROTOCOL.md"),
            config_sha256=_sha256("config.yaml"),
            baseline=configuration["baseline"],
            population=corpora.counts(analysis.population),
            paper_sized_splits=dict(
                n=len(splits),
                seeds=[splits.seeds[0], splits.seeds[-1]],
                split_size=int(splits.rows.shape[1]),
                level=configuration["paper_sized_splits"]["level"],
                sha256=hashlib.sha256(splits.rows.tobytes()).hexdigest(),
            ),
            llm=dict(self._llm_run(analysis), requested_config=configuration["llm"]),
            environment=self.environment,
            unit_tests=self.unit_tests,
            outputs={os.path.relpath(path, EXPERIMENT): sources.sha256_file(path) for path in written},
        )

    def _validation(self, analysis):
        llm_run = self._llm_run(analysis)
        return dict(
            mode=self.configuration.mode,
            unit_tests=self.unit_tests,
            care_identical_to_release=True,
            baseline_population_verified=True,
            baseline_observations_verified=True,
            paper_sized_splits_verified=self.configuration.full,
            llm_queried_in_this_session=self.configuration.query_llm_live,
            llm_replies_verified_before_reuse=not self.configuration.query_llm_live,
            llm_errors=llm_run["errors"],
            api_refusals=llm_run["api_refusals"],
            completed_utc=_utc_now(),
        )

    def _llm_run(self, analysis):
        live = self.configuration.query_llm_live
        identity_directory = self.configuration.output_directory if live else evaluation.COMMITTED_RESULTS
        with open(os.path.join(identity_directory, "llm_request_identity.json"), encoding="utf-8") as file:
            identity = json.load(file)
        return dict(
            evaluation.llm_usage(analysis.sonnet_observations),
            queried_in_this_session=live,
            executed_request_identity=identity,
        )

    def _write_json(self, file_name, content):
        with open(os.path.join(self.configuration.output_directory, file_name), "w", encoding="utf-8") as file:
            json.dump(content, file, indent=2, default=str)


def _git(*arguments):
    return subprocess.run(["git", *arguments], cwd=REPOSITORY, text=True, capture_output=True).stdout.strip()


def _installed_version(package):
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def _locked_versions():
    lockfile = os.path.join(BASELINE_EXPERIMENT, "environment/requirements.lock.txt")
    return dict(line.strip().split("==") for line in open(lockfile, encoding="utf-8") if "==" in line)


def _sha256(relative_path):
    return sources.sha256_file(os.path.join(EXPERIMENT, relative_path))


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
