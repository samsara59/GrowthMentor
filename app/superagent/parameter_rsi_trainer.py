"""Optional local-only LoRA/QLoRA trainer for P6.

This module imports heavy ML dependencies only when an explicitly confirmed
training action is invoked. It never downloads model/tokenizer files.
"""
from __future__ import annotations

import inspect
import math
from pathlib import Path
from typing import Any


def _build_text(row: dict) -> tuple[str, str]:
    prompt = "### Instruction:\n" + row["instruction"].strip()
    if row.get("input_text"):
        prompt += "\n\n### Input:\n" + row["input_text"].strip()
    prompt += "\n\n### Response:\n"
    return prompt, row["output_text"].strip()


def train_local_adapter(*, model_path: str, train_examples: list[dict],
                        validation_examples: list[dict], test_examples: list[dict],
                        output_dir: str | Path, config: dict) -> dict:
    try:
        import torch
        from torch.utils.data import Dataset
        from transformers import (AutoModelForCausalLM, AutoTokenizer, Trainer,
                                  TrainingArguments, DataCollatorForSeq2Seq)
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    except Exception as exc:
        raise RuntimeError("本地训练依赖未就绪。需要 torch、transformers、peft、accelerate；不自动安装。") from exc

    if not torch.cuda.is_available():
        raise RuntimeError("未检测到 CUDA GPU；为避免长时间 CPU 训练，本阶段停止")
    free_bytes, total_bytes = torch.cuda.mem_get_info(0)
    if free_bytes < int(4.5 * (1024 ** 3)):
        raise RuntimeError(f"当前空闲显存 {free_bytes / 1024**3:.2f} GB，小于 4.5 GB。请停止 Ollama 模型后重试")
    if len(train_examples) < 20 or len(validation_examples) < 5 or len(test_examples) < 5:
        raise RuntimeError("训练/验证/测试集样本量不足")

    model_path = str(Path(model_path).resolve())
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True, use_fast=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token or tokenizer.unk_token
    if tokenizer.pad_token is None:
        raise RuntimeError("Tokenizer 没有 pad/eos/unk token，无法安全构建批次")

    # QLoRA is optional and used only if the local Windows/Linux environment can import it.
    use_qlora = False
    try:
        from transformers import BitsAndBytesConfig
        import bitsandbytes  # noqa: F401
        use_qlora = True
        quant_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True,
        )
    except Exception:
        quant_config = None

    load_kwargs: dict[str, Any] = {
        "local_files_only": True,
        "torch_dtype": torch.float16,
        "device_map": "auto",
    }
    if use_qlora:
        load_kwargs["quantization_config"] = quant_config
    model = AutoModelForCausalLM.from_pretrained(model_path, **load_kwargs)
    model.config.use_cache = False
    if use_qlora:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    elif hasattr(model, "gradient_checkpointing_enable"):
        model.gradient_checkpointing_enable()

    suffixes = {name.rsplit(".", 1)[-1] for name, _ in model.named_modules()}
    candidates = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj",
                  "query_key_value", "c_attn")
    targets = [name for name in candidates if name in suffixes]
    if not targets:
        raise RuntimeError("无法识别该模型的 LoRA target_modules；拒绝猜测注入层")
    lora = LoraConfig(
        r=int(config["rank"]), lora_alpha=int(config["alpha"]), lora_dropout=0.05,
        target_modules=targets, bias="none", task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora)

    max_length = int(config["max_length"])

    class SFTDataset(Dataset):
        def __init__(self, rows):
            self.rows = rows
        def __len__(self):
            return len(self.rows)
        def __getitem__(self, index):
            prompt, answer = _build_text(self.rows[index])
            prompt_ids = tokenizer(prompt, add_special_tokens=True)["input_ids"]
            full_ids = tokenizer(prompt + answer + (tokenizer.eos_token or ""),
                                 add_special_tokens=True, truncation=True,
                                 max_length=max_length)["input_ids"]
            labels = list(full_ids)
            prefix = min(len(prompt_ids), len(labels))
            labels[:prefix] = [-100] * prefix
            if not any(label != -100 for label in labels):
                raise RuntimeError("样本在最大序列长度内没有保留任何目标输出 token；请缩短 prompt 或增加 max_length")
            return {"input_ids": full_ids, "attention_mask": [1] * len(full_ids), "labels": labels}

    collator = DataCollatorForSeq2Seq(tokenizer=tokenizer, model=model, padding=True, label_pad_token_id=-100)
    params = inspect.signature(TrainingArguments.__init__).parameters
    kwargs = {
        "output_dir": str(output_dir / "trainer_tmp"),
        "per_device_train_batch_size": 1,
        "gradient_accumulation_steps": 8,
        "num_train_epochs": int(config["epochs"]),
        "learning_rate": float(config["learning_rate"]),
        "fp16": True,
        "gradient_checkpointing": True,
        "logging_steps": 5,
        "save_strategy": "no",
        "report_to": [],
        "remove_unused_columns": False,
        "optim": "adamw_torch",
    }
    if "eval_strategy" in params:
        kwargs["eval_strategy"] = "no"
    elif "evaluation_strategy" in params:
        kwargs["evaluation_strategy"] = "no"
    args = TrainingArguments(**kwargs)
    trainer = Trainer(
        model=model, args=args, train_dataset=SFTDataset(train_examples),
        data_collator=collator, tokenizer=tokenizer,
    )
    baseline_validation = trainer.evaluate(eval_dataset=SFTDataset(validation_examples), metric_key_prefix="baseline_validation")
    baseline_test = trainer.evaluate(eval_dataset=SFTDataset(test_examples), metric_key_prefix="baseline_test")
    trainer.train()
    final_validation = trainer.evaluate(eval_dataset=SFTDataset(validation_examples), metric_key_prefix="final_validation")
    final_test = trainer.evaluate(eval_dataset=SFTDataset(test_examples), metric_key_prefix="final_test")
    model.save_pretrained(output_dir)
    tokenizer.save_pretrained(output_dir)
    shutil_path = output_dir / "p6_training_metadata.json"
    import json
    metrics = {
        "baseline_validation_loss": float(baseline_validation.get("baseline_validation_loss", baseline_validation.get("eval_loss", math.inf))),
        "final_validation_loss": float(final_validation.get("final_validation_loss", final_validation.get("eval_loss", math.inf))),
        "baseline_test_loss": float(baseline_test.get("baseline_test_loss", baseline_test.get("eval_loss", math.inf))),
        "final_test_loss": float(final_test.get("final_test_loss", final_test.get("eval_loss", math.inf))),
        "train_samples": len(train_examples), "validation_samples": len(validation_examples),
        "test_samples": len(test_examples), "quantization": "4bit_nf4" if use_qlora else "fp16",
        "lora_target_modules": targets, "rank": config["rank"], "alpha": config["alpha"],
        "epochs": config["epochs"], "max_length": max_length,
        "gpu_name": torch.cuda.get_device_name(0),
        "gpu_total_gb": round(total_bytes / 1024**3, 2),
    }
    shutil_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        import shutil
        shutil.rmtree(output_dir / "trainer_tmp", ignore_errors=True)
    except Exception:
        pass
    del trainer, model
    torch.cuda.empty_cache()
    return metrics
