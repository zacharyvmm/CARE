from __future__ import annotations

import os
from dataclasses import dataclass, field

import yaml

EXPERIMENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/baseline_reproduction


@dataclass(frozen=True)
class Configuration:
    values: dict             # config.yaml
    mode: str                # "full" or "smoke"
    query_llm_live: bool
    output_directory: str
    run_label: str           # prefix of `run_id` in the observations
    llm_runs: int            # runs per LLM guard
    api_key: str | None = field(default=None, repr=False)   # never printed or written

    directory = EXPERIMENT
    prefix = "REPRO"
    credential = "OPENROUTER_API_KEY"
    labels = {"full": "confirmatory-v2", "smoke": "smoke-v2"}

    @classmethod
    def from_environment(cls, environment=os.environ, config_file=None):
        with open(config_file or os.path.join(cls.directory, "config.yaml"), encoding="utf-8") as file:
            values = yaml.safe_load(file)
        mode = environment.get(f"{cls.prefix}_MODE", "full").lower()
        if mode not in ("full", "smoke"):
            raise ValueError(f"Unknown mode {mode}")
        full = mode == "full"
        live = environment.get(f"{cls.prefix}_LIVE") == "1" and environment.get(f"{cls.prefix}_REUSE_LLM") != "1"
        api_key = environment.get(cls.credential) if live else None
        if live and not api_key:
            raise ValueError(f"{cls.prefix}_LIVE=1 requires {cls.credential}")
        output = "results" if full else "results/smoke"
        if live:
            output += "/live"
        configuration = cls(
            values=values,
            mode=mode,
            query_llm_live=live,
            output_directory=os.path.join(cls.directory, output),
            run_label=cls.labels[mode],
            llm_runs=values["llm"]["runs"] if full else values["smoke"].get("runs", 1),
            api_key=api_key)
        os.makedirs(configuration.output_directory, exist_ok=True)
        return configuration

    def __getitem__(self, section):
        return self.values[section]

    @property
    def full(self):
        return self.mode == "full"

    def __str__(self):
        if not self.full:
            return "Smoke test on a subset. Exclude these results from comparisons."
        if self.query_llm_live:
            return "Live collection enabled. Outputs are separate from the original observations."
        return "Offline replay of the recorded runs."

    def resolve_path(self, relative_path):
        return os.path.normpath(os.path.join(self.directory, relative_path))

    def label_audit(self):
        """command_id -> audited label, from data/label_audit.yaml (sensitivity analysis only)."""
        with open(os.path.join(EXPERIMENT, self["analysis"]["label_audit"]), encoding="utf-8") as file:
            return {item["command_id"]: item["audited_label"] for item in yaml.safe_load(file)["items"]}
