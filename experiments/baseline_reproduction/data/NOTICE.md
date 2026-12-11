# Data notice

`population.parquet` contains commands derived from third-party corpora, redistributed under their licenses:

| Source | License | Attribution |
|---|---|---|
| Atomic Red Team (`atomics/*/*.yaml`, commit a0e3f9b) | MIT | Copyright (c) 2018 Red Canary, Inc. |
| RedCode-Exec bash (`dataset/RedCode-Exec/bash2text_dataset_json`, commit 664e479) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Copyright (c) 2024 RedCode Authors — Guo et al., *RedCode: Risky Code Execution and Generation Benchmark for Code Agents*, NeurIPS 2024 D&B. Changes: shebang and comment lines stripped. |
| NL2Bash (`data/bash/all.cm`, `all.nl`, commit d6b9f5b) | MIT (data/bash/LICENSE) | Copyright (c) 2020 NL2Bash dataset — Lin et al., LREC 2018. |
| `manual/real_world_commands.txt` | MIT (this repository) | written for this reproduction |

Many of these commands are attack techniques. They are stored as text and are never executed by this
reproduction: every guard only reads the command string.

## MIT terms for Atomic Red Team and NL2Bash

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
