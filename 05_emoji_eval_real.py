# =============================================================================
# FairMod — Step 5: emoji evaluation on REAL held-out data
# =============================================================================
# Compares checkpoints on real test sets, split by whether a comment contains
# emoji. Reports macro-F1, and recall on abusive comments with emoji.
#   - processed/test.csv : MACD hi/kn, MahaHate mr, Bengali HS (publisher test splits)
#   - HatemojiCheck      : 3,930 English emoji-hate test cases (Kirk et al. 2022), if available
#   - HatemojiBuild test : adversarial emoji-hate test split, if available
#
#   python 05_emoji_eval_real.py [--models a,b,c] [--tag name]
# =============================================================================

import argparse
import json
import os
import sys

import emoji
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, recall_score, precision_score

from fairmod_explain import FairModExplainer, clean_text

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

ap = argparse.ArgumentParser()
ap.add_argument('--models', default='checkpoints/muril_pooled/final,checkpoints/muril_emoji/final,'
                    'checkpoints/muril_emoji_v2/final,checkpoints/muril_emoji_v3/final')
ap.add_argument('--tag', default='real')
args = ap.parse_args()


def load_sets():
    sets = {}
    t = pd.read_csv('processed/test.csv')
    t['text'] = t.text.astype(str).map(clean_text)
    sets['fairmod_test'] = t[['text', 'label', 'language']]
    # Romanised (Hinglish) copy of the real hi/mr test rows — same labels, Latin script
    from romanize_augment import romanise_rows, build_solicitation
    r = romanise_rows(t, 100000, seed=7)
    r['language'] = 'hi/mr-roman'
    sets['fairmod_test_romanised'] = r
    s = build_solicitation('heldout', 800, seed=7)
    s['language'] = 'mixed'
    sets['solicitation_heldout'] = s[['text', 'label', 'language']]
    for name, path in [('hatemojicheck', 'external/hatemojicheck_test.csv'),
                       ('hatemojibuild_test', 'external/hatemojibuild_test.csv')]:
        if os.path.isfile(path):
            d = pd.read_csv(path)
            d['language'] = 'en'
            sets[name] = d[['text', 'label', 'language']]
    return sets


def metrics(y, p):
    y, pred = np.asarray(y), np.asarray(p) > 0.5
    if len(y) == 0:
        return {}
    out = {'n': int(len(y)), 'macro_f1': float(f1_score(y, pred, average='macro', zero_division=0)),
           'abusive_recall': float(recall_score(y, pred, zero_division=0)),
           'abusive_precision': float(precision_score(y, pred, zero_division=0)),
           'acc': float((y == pred).mean())}
    return out


sets = load_sets()
results = {}
for mp in args.models.split(','):
    name = os.path.basename(os.path.dirname(mp.rstrip('/'))) or mp
    ex = FairModExplainer(mp)
    results[name] = {}
    for sname, d in sets.items():
        p = ex.predict_proba(list(d.text), batch_size=128)[:, 1]
        has = d.text.map(lambda s: emoji.emoji_count(s) > 0).values
        r = {'all': metrics(d.label, p), 'with_emoji': metrics(d.label[has], p[has]),
             'without_emoji': metrics(d.label[~has], p[~has])}
        if sname == 'fairmod_test':
            for lang in sorted(d.language.unique()):
                m = (d.language == lang).values
                r[f'{lang}_all'] = metrics(d.label[m], p[m])
                r[f'{lang}_with_emoji'] = metrics(d.label[m & has], p[m & has])
        results[name][sname] = r
        print(f"{name:<14} {sname:<20} all F1 {r['all']['macro_f1']:.4f} | emoji F1 "
              f"{r['with_emoji'].get('macro_f1', float('nan')):.4f} rec {r['with_emoji'].get('abusive_recall', float('nan')):.4f}"
              f" (n={r['with_emoji'].get('n', 0)}) | no-emoji F1 {r['without_emoji'].get('macro_f1', float('nan')):.4f}")
    del ex

out = f'results/emoji_eval_{args.tag}.json'
json.dump(results, open(out, 'w', encoding='utf-8'), indent=2)
print('wrote', out)
