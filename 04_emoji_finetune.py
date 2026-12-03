# =============================================================================
# FairMod — Step 4: emoji-aware continued fine-tuning (runs locally on GPU)
# =============================================================================
# Starts FROM the existing checkpoints/muril_pooled/final (no retraining from
# scratch), adds emoji tokens with name-initialised embeddings (fairmod_emoji.py),
# and continues fine-tuning for one pass over the original train split plus
# emoji-composition augmentation (emoji_augment.py).
#
# Writes  checkpoints/muril_emoji/final        (load with MODEL_ID=... python app.py)
#         results/emoji_results.json           (val F1 per language + emoji suite)
#         results/emoji_suite_predictions.csv
#
# Run:  python 04_emoji_finetune.py            (~10-15 min on an RTX 5070 Ti)
#       python 04_emoji_finetune.py --eval-only
# =============================================================================

import argparse
import json
import os
import random
import time

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

from emoji_augment import build_augmentation
from fairmod_emoji import EmojiProcessor, build_emoji_vocab, emoji_name, extend_model
from fairmod_explain import clean_text

SRC = 'checkpoints/muril_pooled/final'
DST = 'checkpoints/muril_emoji/final'
MAX_LENGTH, BATCH, LR, SEED = 128, 32, 2e-5, 42
AUG_TRAIN_N = 8000

ap = argparse.ArgumentParser()
ap.add_argument('--eval-only', action='store_true')
ap.add_argument('--epochs', type=float, default=1.0)
args = ap.parse_args()

random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
dev = 'cuda'
os.makedirs('results', exist_ok=True)

train = pd.read_csv('processed/train.csv')
val = pd.read_csv('processed/val.csv')
train['text'] = train.text.astype(str).map(clean_text)
val['text'] = val.text.astype(str).map(clean_text)

aug_train = build_augmentation(train[train.label == 0].text, 'train', n=AUG_TRAIN_N, seed=SEED)
suite = build_augmentation(val[val.label == 0].text, 'heldout', n=2000, seed=SEED + 1)
seen_suite = build_augmentation(val[val.label == 0].text, 'train', n=1000, seed=SEED + 2)
seen_suite['functionality'] = 'seen_' + seen_suite.functionality
suite = pd.concat([suite, seen_suite], ignore_index=True)
suite = suite[~suite.text.isin(set(aug_train.text))].reset_index(drop=True)
print(f'train {len(train)} + aug {len(aug_train)} | val {len(val)} | emoji suite {len(suite)}')


@torch.no_grad()
def predict(model, tok, texts, bs=128):
    model.eval()
    out = []
    for i in range(0, len(texts), bs):
        enc = tok(list(texts[i:i + bs]), truncation=True, max_length=MAX_LENGTH, padding=True,
                  return_tensors='pt').to(dev)
        with torch.autocast('cuda', dtype=torch.bfloat16):
            out.append(torch.softmax(model(**enc).logits.float(), -1)[:, 1].cpu().numpy())
    return np.concatenate(out)


def demojize_text(t):
    import emoji
    return emoji.replace_emoji(t, replace=lambda e, d: f' ({emoji_name(e)}) ')


def evaluate(name, model, tok, prep):
    pv = predict(model, tok, [prep(t) for t in val.text])
    res = {'val_macro_f1': float(f1_score(val.label, pv > 0.5, average='macro'))}
    for lang, g in val.assign(p=pv).groupby('language'):
        res[f'val_f1_{lang}'] = float(f1_score(g.label, g.p > 0.5, average='macro'))
    em = val.text.str.contains(r'[\U0001F300-\U0001FAFF☀-➿]', regex=True)
    res['val_f1_emoji_subset'] = float(f1_score(val.label[em], pv[em] > 0.5, average='macro'))
    ps = predict(model, tok, [prep(t) for t in suite.text])
    suite[f'p_{name}'] = ps
    res['suite_acc'] = float(((ps > 0.5) == suite.label).mean())
    for f, g in suite.assign(p=ps).groupby('functionality'):
        res[f'suite_acc_{f}'] = float(((g.p > 0.5) == g.label).mean())
    print(name, json.dumps({k: round(v, 4) for k, v in res.items()}, indent=1, ensure_ascii=False))
    return res


results = {}

# --- Baselines on the ORIGINAL checkpoint ------------------------------------
tok0 = AutoTokenizer.from_pretrained(SRC)
model0 = AutoModelForSequenceClassification.from_pretrained(SRC).to(dev)
results['original'] = evaluate('original', model0, tok0, lambda t: t)
results['original_demojize'] = evaluate('original_demojize', model0, tok0, demojize_text)

if not args.eval_only:
    # --- Extend vocab + embeddings ------------------------------------------
    vocab = build_emoji_vocab(train.text, min_count=3)
    proc = EmojiProcessor(vocab)
    tok, model = tok0, model0
    n_added = extend_model(model, tok, vocab)
    print(f'added {n_added} emoji tokens (vocab {len(tok)})')
    results['emoji_init_only'] = evaluate('emoji_init_only', model, tok, proc)

    # --- Continued fine-tuning ---------------------------------------------
    data = pd.concat([train[['text', 'label']], aug_train[['text', 'label']],
                      aug_train[['text', 'label']]], ignore_index=True)   # aug seen twice
    data['text'] = data.text.map(proc)
    data = data.sample(frac=1, random_state=SEED).reset_index(drop=True)
    w = torch.tensor(len(data) / (2 * np.bincount(data.label)), dtype=torch.float, device=dev)

    def collate(batch):
        enc = tok([b[0] for b in batch], truncation=True, max_length=MAX_LENGTH, padding=True, return_tensors='pt')
        enc['labels'] = torch.tensor([b[1] for b in batch])
        return enc

    dl = DataLoader(list(zip(data.text, data.label)), batch_size=BATCH, shuffle=True, collate_fn=collate)
    steps = int(len(dl) * args.epochs)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=0.01)
    sch = get_linear_schedule_with_warmup(opt, int(0.06 * steps), steps)
    lossf = torch.nn.CrossEntropyLoss(weight=w)
    model.train()
    t0, step = time.time(), 0
    while step < steps:
        for batch in dl:
            batch = batch.to(dev)
            labels = batch.pop('labels')
            with torch.autocast('cuda', dtype=torch.bfloat16):
                logits = model(**batch).logits
            loss = lossf(logits.float(), labels)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sch.step(); opt.zero_grad(set_to_none=True)
            step += 1
            if step % 200 == 0:
                print(f'step {step}/{steps} loss {loss.item():.4f} {time.time() - t0:.0f}s', flush=True)
            if step >= steps:
                break
        model.train()

    os.makedirs(DST, exist_ok=True)
    model.save_pretrained(DST)
    tok.save_pretrained(DST)
    proc.save(DST)
    print('saved', DST)
    results['emoji_finetuned'] = evaluate('emoji_finetuned', model, tok, proc)
    results['meta'] = {'emoji_tokens_added': n_added, 'aug_train_rows': len(aug_train),
                       'train_rows': len(train), 'epochs': args.epochs, 'lr': LR,
                       'train_seconds': round(time.time() - t0)}

json.dump(results, open('results/emoji_results.json', 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
suite.to_csv('results/emoji_suite_predictions.csv', index=False, encoding='utf-8')
print('wrote results/emoji_results.json')
