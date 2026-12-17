import json, torch, sys
from pathlib import Path
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from peft import prepare_model_for_kbit_training

model_path = "/home/renmengjie/models/Qwen2.5-7B-Instruct"
tok = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
if tok.pad_token_id is None:
    tok.pad_token = tok.eos_token
row = json.loads(open("/home/renmengjie/dureader/train.jsonl", encoding="utf-8").readline())
prompt = tok.apply_chat_template(row["messages"], tokenize=False, add_generation_prompt=True)
target = row["target"] + (tok.eos_token or "")
pid = tok(prompt, add_special_tokens=False)["input_ids"]
tid = tok(target, add_special_tokens=False)["input_ids"]
ids = torch.tensor([pid + tid])
labels = torch.tensor([[-100] * len(pid) + tid])
print("prompt_len", len(pid), "target_len", len(tid), "target", row["target"][:80], flush=True)

qcfg = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
model = AutoModelForCausalLM.from_pretrained(model_path, quantization_config=qcfg, torch_dtype=torch.bfloat16, device_map="auto", trust_remote_code=True)
print("loaded", flush=True)
model.eval()
with torch.inference_mode():
    out = model(input_ids=ids.cuda(), labels=labels.cuda())
print("eval loss", out.loss, "logits finite", torch.isfinite(out.logits).all().item(), "logits sample", out.logits[0, -1, :5])
model.train()
model2 = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
print("prepared", flush=True)
out = model2(input_ids=ids.cuda(), labels=labels.cuda())
print("train loss", out.loss, "finite", torch.isfinite(out.loss).item(), flush=True)
try:
    out.loss.backward()
    print("backward ok", flush=True)
except Exception as e:
    print("backward err", type(e).__name__, e, flush=True)
