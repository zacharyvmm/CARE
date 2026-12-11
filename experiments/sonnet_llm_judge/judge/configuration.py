from __future__ import annotations

import os
from dataclasses import dataclass, field

import yaml

EXPERIMENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY = os.path.dirname(os.path.dirname(EXPERIMENT))


@dataclass(frozen=True)
class Configuration:
    values: dict
    mode: str
    query_llm_live: bool
    output_directory: str
    run_label: str
    llm_runs: int
    api_key: str | None = field(default=None, repr=False)

    @classmethod
    def from_environment(cls, environment=os.environ, config_file=None):
        with open(config_file or os.path.join(EXPERIMENT, "config.yaml"), encoding="utf-8") as file:
            values = yaml.safe_load(file)
        mode = environment.get("SONNET_MODE", "full").lower()
        if mode not in ("full", "smoke"):
            raise ValueError(f"Unknown mode {mode}")
        full = mode == "full"
        live = environment.get("SONNET_LIVE") == "1" and environment.get("SONNET_REUSE_LLM") != "1"
        api_key = environment.get("ANTHROPIC_API_KEY") if live else None
        if live and not api_key:
            raise ValueError("SONNET_LIVE=1 requires ANTHROPIC_API_KEY")
        output = "results" if full else "results/smoke"
        if live:
            output += "/live"
        configuration = cls(
            values=values,
            mode=mode,
            query_llm_live=live,
            output_directory=os.path.join(EXPERIMENT, output),
            run_label="sonnet-5-5-low-v1" if full else "smoke-sonnet-5-5-low-v1",
            llm_runs=values["llm"]["runs"] if full else values["smoke"]["runs"],
            api_key=api_key,
        )
        os.makedirs(configuration.output_directory, exist_ok=True)
        return configuration

    def __getitem__(self, section):
        return self.values[section]

    @property
    def full(self):
        return self.mode == "full"

    @property
    def condition_name(self):
        return self.values["condition_name"]

    @property
    def verbatim_condition_name(self):
        return self.values["verbatim_condition_name"]

    def resolve_path(self, relative_path):
        return os.path.normpath(os.path.join(EXPERIMENT, relative_path))

    def __str__(self):
        mode = "FULL protocol" if self.full else "SMOKE MODE — NOT A FULL RUN"
        llm = (
            "live requests enabled"
            if self.query_llm_live
            else "not queried: committed observations are verified and reused"
        )
        return f"Mode:    {mode}\nLLM:     {llm}\nOutputs: {os.path.relpath(self.output_directory, EXPERIMENT)}/"
