# =============================================================================
# FairMod — Step 7 (v3): v2 + romanised Hinglish + sexual-solicitation patterns
# Same as Step 6, starting from muril_emoji_v2, with two extra data sources from
# romanize_augment.py. See EMOJI_MODULE.md section 4c. Original Step-6 header:
# -----------------------------------------------------------------------------
# FairMod — Step 6: continue from muril_emoji on REAL emoji-hate data
# =============================================================================
# Source : checkpoints/muril_emoji/final   (Step 4 output)
# Data   : HatemojiBuild train (Kirk et al. 2022, CC BY 4.0, 4,728 adversarial
#          emoji-hate examples, English)  x3
#          + 30k replay rows from processed/train.csv (prevents forgetting Indic)
#          + the Step-4 composition augmentation (keeps Indic emoji patterns)
# Held out: HatemojiBuild test, HatemojiCheck, processed/test.csv (never trained on)
# Output : checkpoints/muril_emoji_v2/final, then run 05_emoji_eval_real.py
#
#   python 06_emoji_finetune_real.py [--epochs 2]
# =============================================================================

import argparse
import os
import random
import sys
import time

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

from emoji_augment import build_augmentation
from romanize_augment import build_solicitation, romanise_rows
from fairmod_emoji import EmojiProcessor, build_emoji_vocab, extend_model
from fairmod_explain import clean_text

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

SRC, DST = 'checkpoints/muril_emoji_v2/final', 'checkpoints/muril_emoji_v3/final'
MAX_LENGTH, BATCH, LR, SEED = 128, 32, 1.5e-5, 42
ap = argparse.ArgumentParser()
ap.add_argument('--epochs', type=float, default=1.5)
args = ap.parse_args()
random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
dev = 'cuda'

train = pd.read_csv('processed/train.csv')
train['text'] = train.text.astype(str).map(clean_text)
hb = pd.read_csv('external/hatemojibuild_train.csv')
hb['text'] = hb.text.astype(str).map(clean_text)
replay = train.sample(30000, random_state=SEED)[['text', 'label']]
aug = build_augmentation(train[train.label == 0].text, 'train', n=8000, seed=SEED)[['text', 'label']]
roman = romanise_rows(train, 20000, seed=SEED)
solic = build_solicitation('train', 3000, seed=SEED)[['text', 'label']]
data = pd.concat([hb[['text', 'label']]] * 2 + [replay, aug, roman] + [solic] * 2, ignore_index=True)
print(f'hatemojibuild {len(hb)} x2 + replay {len(replay)} + aug {len(aug)} + roman {len(roman)} '
      f'+ solicitation {len(solic)} x2 = {len(data)}')

tok = AutoTokenizer.from_pretrained(SRC)
model = AutoModelForSequenceClassification.from_pretrained(SRC).to(dev)
old = EmojiProcessor.load(SRC)
vocab = sorted(old.vocab | set(build_emoji_vocab(hb.text, min_count=2)))
print('new emoji tokens:', extend_model(model, tok, vocab))
proc = EmojiProcessor(vocab)
data['text'] = data.text.map(proc)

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

os.makedirs(DST, exist_ok=True)
model.save_pretrained(DST)
tok.save_pretrained(DST)
proc.save(DST)
print(f'saved {DST} in {time.time() - t0:.0f}s')
