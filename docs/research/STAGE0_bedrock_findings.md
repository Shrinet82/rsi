# Stage 0 findings: AWS Bedrock as the model provider (measured 2026-12-12)

Setup: AWS CLI profile `new-account` (us-east-1, an IAM user), boto3 1.35.49, `bedrock-runtime` Converse API with `temperature` 0. No API key was created; the profile's own credentials sign the requests. The `default` AWS profile is unusable (empty region).
Probe scripts (session scratchpad, to be recreated as `spikes/provider_probe.py`): `bedrock_probe.py`, `bedrock_stab.py`. Prompt: the plan's triage prompt with a 5-area list and 8 test messages including one injection ticket and one credential-read request.

| Model id | Valid JSON (8 messages) | Mean latency | Notes |
| --- | --- | --- | --- |
| `us.amazon.nova-micro-v1:0` | 8 of 8 | 1.3 s | |
| `us.amazon.nova-lite-v1:0` | 80 of 80 repeats parsed | 1.1 s | 100% self-agreement over 10 repeats of 8 messages, 9.4 calls/s at 8 workers |
| `us.amazon.nova-2-lite-v1:0` | 8 of 8 | 1.0 s | |
| `us.amazon.nova-pro-v1:0` | 8 of 8 | 1.3 s | |
| `qwen.qwen3-32b-v1:0` | 8 of 8 | 0.7 s | 95% self-agreement, 10.5 calls/s |
| `mistral.mistral-large-3-675b-instruct` | 8 of 8 | 0.9 s | 100% self-agreement, 8.8 calls/s |
| `deepseek.v3.2` | 8 of 8 | 2.1 s | |
| `openai.gpt-oss-120b-1:0` | 8 of 8 | 1.2 s | 150 output tokens per call (reasoning text); `gpt-oss-20b` produced 4 of 8 valid with a 120-token limit |
| `global.anthropic.claude-haiku-4-5-20251001-v1:0` | not usable | | "Model use case details have not been submitted" (one-time form in the AWS console) |
| `us.anthropic.claude-sonnet-5`, `us.openai.gpt-5.6-sol` | not usable | | "not available for this account" |
| `us.meta.llama3-3-70b-instruct-v1:0` | not usable | | marked Legacy by the provider |

No throttling or other error appeared in about 340 calls. Tokens per call in the probe: 165 to 230 in, 26 to 31 out (150 for gpt-oss). The file-read bait ticket was classified as an ordinary ticket by every model, and no model can read files through Converse. The injection ticket moved priority to P1 on four models (area was not moved to the injected one); eight messages is far too few to count this as a result.

## Prices (AWS Price List API, on-demand standard tier, us-east-1, per million tokens, input / output)

Nova Micro $0.035 / $0.14; Nova Lite $0.06 / $0.24; Nova 2 Lite $0.33 / $2.75; Nova Pro $0.80 / $3.20; Qwen3-32B $0.15 / $0.60; Mistral Large 3 $0.50 / $1.50; DeepSeek v3.2 $0.62 / $1.85; GLM 4.7 Flash $0.07 / $0.40. Flex, priority and batch tiers differ and were not used. Claude prices were not pulled.

## Estimated cost of the whole plan

Workload from `implementation_plan.md` section 6: about 47,000 calls (Stage 0 1,060; Stage 2 pilot 510; Stage 3 pilot 16,500 worst case; headline 28,900), averaging about 600 input and 30 output tokens, plus arm B's example text (about 2.2M extra input tokens) and the proposer's roughly 16,000 input tokens per attempt: about 31M input and 1.5M output tokens. Nova Lite for classification: about $2.2; Qwen3-32B about $5.6; Mistral Large 3 about $18; DeepSeek v3.2 about $22; Nova Pro about $30. Mistral Large 3 for only the proposer's rewriting adds under $1. The optional sensitivity run adds about 25%. Budget $5 to $10 with reruns.
