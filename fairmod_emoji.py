# =============================================================================
# FairMod — emoji-aware preprocessing + tokenizer extension (emoji module)
# =============================================================================
# PROBLEM
#   MuRIL's WordPiece vocab (197k entries) contains ZERO emoji. Every emoji, and
#   every run of emoji glued together ("🍆💦", "😂😂🤣"), collapses to a single
#   [UNK]. So the model literally cannot tell 🙏 from 🖕 or 🍆 from 🍆💦 — it only
#   sees "something unknown was here".
#
# APPROACH (builds on the existing fine-tuned checkpoint, no retraining from scratch)
#   1. Codepoint normalisation: strip variation selectors (U+FE0F) and skin-tone
#      modifiers, so ❤ / ❤️ and 👍 / 👍🏽 share one identity.
#   2. Emoji segmentation: each emoji is isolated with spaces, so a sequence
#      "🍆💦" becomes two tokens the transformer can attend over as a pattern.
#   3. Hybrid vocabulary:
#        - frequent / lexicon emoji -> a dedicated new token each
#        - rare emoji               -> their Unicode CLDR name as text
#                                      ("(flushed face)"), so MuRIL still reads
#                                      their meaning through ordinary subwords.
#   4. Semantic initialisation: each new emoji token's embedding is initialised
#      as the mean MuRIL embedding of its CLDR name (+ a slang gloss for the
#      curated innuendo / insult emoji). The model therefore starts from what the
#      codepoint MEANS, not from what it looks like (cf. emoji2vec, Eisner 2016).
#   5. Fine-tuning continues from checkpoints/muril_pooled/final on the original
#      data plus emoji-composition augmentation (04_emoji_finetune.py).
# =============================================================================

import json
import os
import re

import emoji

EMOJI_CONFIG = 'emoji_config.json'

# Curated lexicon: emoji whose offensive reading comes from slang / composition.
# Gloss text is appended to the CLDR name when initialising the embedding.
SLANG_GLOSS = {
    '🍆': 'penis sexual', '🍑': 'butt sexual', '💦': 'semen sexual', '👅': 'lick sexual',
    '🍌': 'penis sexual', '🥒': 'penis sexual', '🌮': 'vagina sexual', '🍒': 'breasts sexual',
    '🥵': 'horny sexual', '😩': 'moaning sexual', '👉': 'pointing', '👌': 'ok hole',
    '🔞': 'adult sexual', '🖕': 'fuck you insult', '💩': 'shit insult', '🤡': 'clown fool insult',
    '🐷': 'pig insult', '🐖': 'pig insult', '🐕': 'dog insult', '🐶': 'dog', '🐒': 'monkey racist insult',
    '🐵': 'monkey racist insult', '🦍': 'gorilla racist insult', '🐍': 'snake traitor insult',
    '🐀': 'rat insult', '🤮': 'vomit disgust', '🗑': 'trash garbage insult', '🤬': 'cursing abuse',
    '🔪': 'knife violence', '🔫': 'gun violence', '💣': 'bomb violence', '☠': 'death threat',
    '🩸': 'blood violence', '⚰': 'coffin death threat', '🪓': 'axe violence',
}

_MODIFIERS = re.compile('[︎️\U0001F3FB-\U0001F3FF]')


def emoji_name(e):
    """CLDR short name as plain words: '🍆' -> 'eggplant'."""
    n = emoji.demojize(e, delimiters=('', ''))
    return n.replace('_', ' ').replace('-', ' ').strip()


def normalise_emoji(e):
    return _MODIFIERS.sub('', e)


class EmojiProcessor:
    """
    Text -> model-ready text. `vocab` is the set of emoji that own a token;
    everything else is demojized to its name in parentheses.
    """

    def __init__(self, vocab):
        self.vocab = set(vocab)

    def __call__(self, text):
        text = str(text)
        out, last = [], 0
        for m in emoji.emoji_list(text):
            out.append(text[last:m['match_start']])
            e = normalise_emoji(m['emoji'])
            out.append(f' {e} ' if e in self.vocab else f' ({emoji_name(e)}) ')
            last = m['match_end']
        out.append(text[last:])
        return re.sub(r'\s+', ' ', ''.join(out)).strip()

    def save(self, folder):
        with open(os.path.join(folder, EMOJI_CONFIG), 'w', encoding='utf-8') as f:
            json.dump({'emoji_vocab': sorted(self.vocab)}, f, ensure_ascii=False, indent=0)

    @classmethod
    def load(cls, folder):
        """Returns None for a checkpoint that predates the emoji module."""
        p = os.path.join(folder, EMOJI_CONFIG)
        if not os.path.isfile(p):
            return None
        with open(p, encoding='utf-8') as f:
            return cls(json.load(f)['emoji_vocab'])


def build_emoji_vocab(texts, min_count=3):
    """Emoji seen >= min_count times in `texts`, plus the whole curated lexicon."""
    from collections import Counter
    c = Counter()
    for t in texts:
        for m in emoji.emoji_list(str(t)):
            c[normalise_emoji(m['emoji'])] += 1
    vocab = {e for e, n in c.items() if n >= min_count}
    vocab |= {normalise_emoji(e) for e in SLANG_GLOSS}
    return sorted(vocab)


def extend_model(model, tokenizer, vocab):
    """
    Add one token per emoji and initialise each new embedding row from the mean
    of MuRIL's own embeddings for the emoji's name (+ slang gloss). Returns the
    number of tokens added.
    """
    import torch
    new = [e for e in vocab if e not in tokenizer.get_vocab()]
    # Name lookups must be computed with the ORIGINAL vocab, before adding tokens.
    name_ids = {}
    for e in new:
        desc = emoji_name(e)
        gloss = SLANG_GLOSS.get(e)
        if gloss:
            desc = f'{desc} {gloss}'
        name_ids[e] = tokenizer(desc, add_special_tokens=False)['input_ids'] or [tokenizer.unk_token_id]
    added = tokenizer.add_tokens(new)
    model.resize_token_embeddings(len(tokenizer))
    emb = model.get_input_embeddings().weight
    with torch.no_grad():
        for e in new:
            tid = tokenizer.convert_tokens_to_ids(e)
            emb[tid] = emb[name_ids[e]].mean(0)
    return added
