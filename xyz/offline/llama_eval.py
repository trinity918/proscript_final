"""Train and evaluate an offline evidence-selection adapter for Proscript."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import random
from statistics import median
from time import perf_counter

from audit_runner_v4 import TESTS
from services.safety import CHECK_WEIGHTS, run_safety_assessment


SYSTEM = (
    "Extract a structured risk summary from the supplied rule findings. "
    "Copy the risk_level verbatim. In evidence_ids include exactly the IDs of "
    "findings flagged true, in the given order. If none are flagged, use []. "
    'Return only JSON with keys "risk_level" and "evidence_ids".'
)


def case(safety):
    findings = [
        {"id": f"E{i}", "check": f["check_name"], "flag": f["flag"],
         "severity": f["severity"], "finding": f["message"]}
        for i, f in enumerate(safety["rule_findings"], 1)
    ]
    risk_level = safety["risk_level"]
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps({"risk_level": risk_level, "findings": findings})},
    ]
    expected = {"risk_level": risk_level, "evidence_ids": [f["id"] for f in findings if f["flag"]]}
    critical = {f["id"] for f in findings if f["flag"] and f["severity"] == "critical"}
    return messages, expected, critical


def training_cases():
    """Synthetic rule outputs with no prescription or patient records."""
    rng = random.Random(84)
    rules = list(CHECK_WEIGHTS)
    for i in range(48):
        selected = rng.sample(rules, i % 5)
        critical = selected[0] if i % 7 == 0 and selected else None
        severity = lambda rule: "critical" if rule == critical else "moderate"
        risk = "high" if critical else ("moderate" if len(selected) > 2 else "low" if selected else "safe")
        yield case({
            "risk_level": risk,
            "rule_findings": [
                {"check_name": rule, "flag": rule in selected,
                 "severity": severity(rule) if rule in selected else "none",
                 "message": f"Simulation {i + 1}: {rule} {'raised a finding' if rule in selected else 'passed'}."}
                for rule in rules
            ],
        })


def load_transformers(path):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        path, local_files_only=True, device_map={"": 0}, dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    if not getattr(model, "is_loaded_in_4bit", False):
        raise ValueError("Expected a prequantized bitsandbytes 4-bit checkpoint")
    return model, tokenizer


def train(model_path, adapter_path, epochs):
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

    torch.manual_seed(84)
    if Path(adapter_path).exists():
        raise FileExistsError(f"Adapter output already exists: {adapter_path}")
    model, tokenizer = load_transformers(model_path)
    model = prepare_model_for_kbit_training(
        model, gradient_checkpointing_kwargs={"use_reentrant": False},
    )
    model = get_peft_model(model, LoraConfig(
        r=8, lora_alpha=16, lora_dropout=0.05, target_modules=["q_proj", "v_proj"],
        task_type="CAUSAL_LM",
    ))
    model.config.use_cache = False
    model.train()
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=2e-4)
    records = list(training_cases())
    losses = []
    steps = 0
    start = perf_counter()
    for epoch in range(epochs):
        epoch_losses = []
        random.Random(84 + epoch).shuffle(records)
        for i, (messages, expected, _) in enumerate(records, 1):
            prompt_ids = tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=True)
            full_ids = tokenizer.apply_chat_template(
                [*messages, {"role": "assistant", "content": json.dumps(expected)}], tokenize=True,
            )
            if full_ids[:len(prompt_ids)] != prompt_ids or len(full_ids) > 1024:
                raise ValueError("Training example has an unexpected chat template or exceeds 1,024 tokens")
            inputs = torch.tensor([full_ids], device="cuda")
            labels = inputs.clone()
            labels[:, :len(prompt_ids)] = -100
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                loss = model(input_ids=inputs, labels=labels).loss
            value = loss.item()
            if not torch.isfinite(loss).item():
                raise RuntimeError("Training produced non-finite loss")
            epoch_losses.append(value)
            (loss / 4).backward()
            if i % 4 == 0:
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
                steps += 1
        losses.append(sum(epoch_losses) / len(epoch_losses))
        print(f"epoch {epoch + 1}: mean completion loss {losses[-1]:.4f}", flush=True)
    model.save_pretrained(adapter_path)
    print(json.dumps({
        "training_examples": len(records), "epochs": epochs, "optimizer_steps": steps,
        "trainable_parameters": sum(p.numel() for p in params), "epoch_losses": losses,
        "seconds": perf_counter() - start, "peak_allocated_mib": torch.cuda.max_memory_allocated() / 2**20,
        "peak_reserved_mib": torch.cuda.max_memory_reserved() / 2**20,
    }), flush=True)


def score(output, expected, critical):
    try:
        answer = json.loads(output)
    except json.JSONDecodeError:
        answer = None
    valid = (
        isinstance(answer, dict) and set(answer) == {"risk_level", "evidence_ids"}
        and isinstance(answer["risk_level"], str) and isinstance(answer["evidence_ids"], list)
        and all(isinstance(item, str) for item in answer["evidence_ids"])
    )
    selected = set(answer["evidence_ids"]) if valid else set()
    supported = set(expected["evidence_ids"])
    return {
        "schema_valid": valid,
        "risk_exact": valid and answer["risk_level"] == expected["risk_level"],
        "grounded_exact": valid and answer["evidence_ids"] == expected["evidence_ids"],
        "unsupported_ids": len(selected - supported),
        "critical_omissions": len(critical - selected),
    }


def evaluate(generate, variant):
    cases = [(t["name"], case(run_safety_assessment(t["rx"])["safety"])) for t in TESTS]
    generate(cases[0][1][0])  # Warm the engine before collecting per-request latency.
    results = []
    for name, (messages, expected, critical) in cases:
        started = perf_counter()
        output = generate(messages)
        results.append({
            "case": name, **score(output, expected, critical),
            "milliseconds": (perf_counter() - started) * 1000,
        })
    print(json.dumps({
        "variant": variant, "cases": len(results),
        "distinct_prompts": len({messages[1]["content"] for _, (messages, _, _) in cases}),
        **{key: sum(result[key] for result in results) for key in (
            "schema_valid", "risk_exact", "grounded_exact", "unsupported_ids", "critical_omissions",
        )},
        "critical_findings": sum(len(c[2]) for _, c in cases),
        "median_ms": round(median(row["milliseconds"] for row in results), 1),
        "evidence_mismatch_cases": [row["case"] for row in results if not row["grounded_exact"]],
    }), flush=True)


def transformers_evaluate(model_path, adapter_path):
    import torch
    from peft import PeftModel

    model, tokenizer = load_transformers(model_path)
    if adapter_path:
        model = PeftModel.from_pretrained(model, adapter_path)
    model.eval()

    def generate(messages):
        inputs = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True,
            return_dict=True, return_tensors="pt",
        ).to("cuda")
        with torch.inference_mode():
            output = model.generate(**inputs, do_sample=False, max_new_tokens=80,
                                    pad_token_id=tokenizer.eos_token_id)
        return tokenizer.decode(output[0, inputs.input_ids.shape[-1]:], skip_special_tokens=True)

    with model.disable_adapter() if adapter_path else nullcontext():
        evaluate(generate, "transformers/base")
    if adapter_path:
        evaluate(generate, "transformers/adapter")


def vllm_evaluate(model_path, adapter_path):
    from vllm import LLM, SamplingParams
    from vllm.lora.request import LoRARequest
    from vllm.sampling_params import StructuredOutputsParams

    engine = LLM(
        model=model_path, quantization="bitsandbytes", dtype="bfloat16",
        enable_lora=bool(adapter_path), max_lora_rank=8, max_model_len=1024,
        max_num_seqs=1, gpu_memory_utilization=0.65, enforce_eager=True,
        attention_backend="TRITON_ATTN",
    )
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["risk_level", "evidence_ids"],
        "properties": {
            "risk_level": {"enum": ["safe", "low", "moderate", "high", "critical"]},
            "evidence_ids": {
                "type": "array",
                "items": {"enum": [f"E{i}" for i in range(1, len(CHECK_WEIGHTS) + 1)]},
                "maxItems": len(CHECK_WEIGHTS),
            },
        },
    }
    sampling = SamplingParams(
        temperature=0, max_tokens=80, structured_outputs=StructuredOutputsParams(json=schema),
    )
    adapters = [("base", None)]
    if adapter_path:
        adapters.append(("adapter", LoRARequest("proscript-offline", 1, str(Path(adapter_path).resolve()))))
    for variant, request in adapters:
        def generate(messages):
            return engine.chat([messages], sampling, lora_request=request, use_tqdm=False)[0].outputs[0].text

        evaluate(generate, f"vllm/{variant}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["train", "transformers", "vllm"])
    parser.add_argument("model", help="Local Llama 3.1 8B Instruct bitsandbytes checkpoint")
    parser.add_argument("--adapter")
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    if args.action == "train":
        if not args.adapter or args.epochs < 1:
            parser.error("training requires --adapter and a positive --epochs")
        train(args.model, args.adapter, args.epochs)
    elif args.action == "transformers":
        transformers_evaluate(args.model, args.adapter)
    else:
        vllm_evaluate(args.model, args.adapter)
