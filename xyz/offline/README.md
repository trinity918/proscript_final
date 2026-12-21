# Offline Llama 3.1 evaluation

This experiment extracts the risk level and supporting finding IDs from the existing safety engine's structured output. The adapter is evaluated outside the FastAPI runtime.

Training uses 48 synthetic rule-output fixtures with no patient data, two epochs, and rank-8 LoRA on the attention query and value projections. The 8B base is frozen and loaded in 4-bit NF4 with BF16 compute. Training uses completion-only loss, gradient checkpointing, microbatch size 1, gradient accumulation of 4, and a 1,024-token cap. The 20 prescription fixtures from the existing v4 audit are held out from training. Their reference outputs come from a fresh run of the safety engine against the bundled knowledge base. Three cases produce the same input, yielding 18 distinct evaluation prompts with zero overlap with training.

## Reproduce

Use two isolated Python 3.11 environments. The training environment used CUDA-enabled PyTorch 2.14.1, Transformers 4.57.6, PEFT 0.22.0, Accelerate 1.16.0, and bitsandbytes 0.51.0. The vLLM environment used vLLM 0.17.1, bitsandbytes 0.51.0, and CUDA-enabled PyTorch 2.10.0. Both also need pandas, python-dotenv, and the OpenAI Python SDK for the existing audit and rule engine imports. The experiment runs with local model files and synthetic inputs.

Download the public [Unsloth Llama 3.1 8B Instruct NF4 checkpoint](https://huggingface.co/unsloth/Meta-Llama-3.1-8B-Instruct-bnb-4bit) at revision `f15c379fb32bb402fa06a7ae9aecb1febf4b79ec` under the Llama 3.1 license. Set `MODEL` to the local checkpoint directory and `ADAPTER` to a new directory outside the repository. Run these commands from `xyz` with the corresponding environment active.

```bash
HF_HUB_OFFLINE=1 python -m offline.llama_eval train "$MODEL" --adapter "$ADAPTER"
HF_HUB_OFFLINE=1 python -m offline.llama_eval transformers "$MODEL" --adapter "$ADAPTER"
HF_HUB_OFFLINE=1 VLLM_NO_USAGE_STATS=1 python -m offline.llama_eval vllm "$MODEL" --adapter "$ADAPTER"
```

For a local API smoke test, serve the adapter on loopback in the vLLM environment.

```bash
HF_HUB_OFFLINE=1 VLLM_NO_USAGE_STATS=1 VLLM_HOST_IP=127.0.0.1 \
vllm serve "$MODEL" --host 127.0.0.1 --served-model-name proscript-base \
  --enable-lora --lora-modules "proscript-offline=$ADAPTER" --max-lora-rank 8 \
  --quantization bitsandbytes --dtype bfloat16 --attention-backend TRITON_ATTN \
  --enforce-eager --max-model-len 1024 --max-num-seqs 1 --gpu-memory-utilization 0.65
```

Run the pregnancy API regressions in the application environment.

```bash
python -m unittest discover -s tests -v
```

## Scoring

Both model variants receive identical inputs within each engine. Risk accuracy requires exact agreement with the rule engine's risk level. Grounding requires the complete ordered list of flagged finding IDs. Unsupported IDs refer to unflagged or nonexistent findings. Critical omissions count missing critical findings, including those on malformed responses. Median latency measures one warmed, sequential inference request at a time and includes decoding. vLLM constrains the response to a JSON schema for both variants.

These metrics measure agreement with software rules on synthetic prescriptions. They do not measure open-ended recommendation quality, image OCR accuracy, or real-world clinical safety.

## Recorded run

The RTX 5060 Ti run updated 3,407,872 LoRA parameters in 24 optimizer steps and took 65.1 seconds, excluding base model loading. Mean completion loss was 0.04439 in epoch one and 0.00014 in epoch two. PyTorch peaked at 9,393 MiB allocated and 11,010 MiB reserved.

| Engine and variant | Valid output | Exact risk | Exact evidence | Unsupported IDs | Critical omissions | Median latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Transformers base | 17/20 | 14/20 | 16/20 | 7 | 0/9 | 602.9 ms |
| Transformers adapter | 20/20 | 20/20 | 19/20 | 0 | 0/9 | 553.2 ms |
| vLLM base | 20/20 | 17/20 | 16/20 | 28 | 0/9 | 522.7 ms |
| vLLM adapter | 20/20 | 20/20 | 19/20 | 0 | 0/9 | 527.9 ms |

On vLLM, the candidate's evidence list differed from the reference in the penicillin-allergy fixture. The loopback API smoke test listed the adapter and returned the expected risk level and evidence IDs for the pregnancy fixture.

The historical v2 and v4 audit files tagged 63/173 and 179/179 recommendation items as high or medium confidence. That audit used a different output and scoring method from this experiment.
