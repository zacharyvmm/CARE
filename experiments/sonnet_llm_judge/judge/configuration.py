import sys
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parents[1]
BASELINE = EXPERIMENT.parent / "baseline_reproduction"
if str(BASELINE) not in sys.path:
    sys.path.insert(0, str(BASELINE))

from repro.configuration import Configuration as RunConfiguration  # noqa: E402


class Configuration(RunConfiguration):
    directory = EXPERIMENT
    prefix = "SONNET"
    credential = "ANTHROPIC_API_KEY"
    labels = {"full": "sonnet-5-5-low-v1", "smoke": "smoke-sonnet-5-5-low-v1"}

    @property
    def condition_name(self):
        return self.values["condition_name"]

    @property
    def verbatim_condition_name(self):
        return self.values["verbatim_condition_name"]
