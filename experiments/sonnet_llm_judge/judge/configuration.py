"""Configuration of one execution: config.yaml plus how this run executes.

    configuration = Configuration.from_environment()
    configuration["llm"]["model"]        # any value of config.yaml
    configuration.full                   # full 11,665-command protocol, or smoke test?
    configuration.query_llm_live         # submit live Anthropic batches, or reuse committed observations?

Environment variables:

    SONNET_MODE         "full" (default) or "smoke" (20 commands, 1 run; never a full experiment)
    ANTHROPIC_API_KEY   when set, the Anthropic Message Batches API is queried live
    SONNET_REUSE_LLM=1  reuse the committed observations even when a key is set
"""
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
        assert mode in ("full", "smoke"), f"unsupported SONNET_MODE: {mode}"
        full = mode == "full"
        api_key = environment.get("ANTHROPIC_API_KEY") or None
        configuration = cls(
            values=values,
            mode=mode,
            query_llm_live=api_key is not None and environment.get("SONNET_REUSE_LLM", "0") != "1",
            output_directory=os.path.join(EXPERIMENT, "results" if full else "results/smoke"),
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
            "queried live via Anthropic Message Batches API"
            if self.query_llm_live
            else "not queried: committed observations are verified and reused"
        )
        return f"Mode:    {mode}\nLLM:     {llm}\nOutputs: {os.path.relpath(self.output_directory, EXPERIMENT)}/"
