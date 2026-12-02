# FairMod emoji module

Makes the MuRIL moderator understand emoji, including multi-emoji "compositions"
such as 🍆💦, without retraining from scratch. It continues fine-tuning from the
existing `checkpoints/muril_pooled/final` weights.

## 1. The problem

MuRIL's WordPiece vocabulary (197,285 entries) contains **no emoji at all**.
Every emoji, and every run of emoji written without spaces, becomes one `[UNK]`:

| Input | MuRIL tokens |
|---|---|
| `🍆💦 tu aaja` | `[UNK] tu aaj ##a` |
| `😂😂🤣` | `[UNK]` |
| `🙏 नमस्ते` / `🖕` | `[UNK] नमस्ते` / `[UNK]` |

So the model cannot tell 🙏 from 🖕, or 🍆 from 🍆💦. This matters: 20% of the
training comments contain emoji (30% in Kannada, 25% in Hindi), and some emoji are
strongly class-linked (🖕 is 92% abusive, 😡 79%, 🌹 8%).

## 2. Related work (short)

- **Hatemoji** (Kirk et al., NAACL 2022): HatemojiCheck, a 3,930-case test suite
  of emoji-based hate in 7 functionalities, and HatemojiBuild, 5,912 adversarial
  training examples. Strong commercial and academic models failed on emoji-based
  hate; training on adversarial emoji examples fixed most of it while keeping
  text-only performance. https://arxiv.org/abs/2108.05921
- **emoji2vec** (Eisner et al., 2016): learns an embedding per emoji from its
  Unicode description, so meaning comes from the codepoint's name, not its image.
- **Demojizing** (replacing emoji with their CLDR names, such as `:eggplant:`) is the
  common cheap baseline. It gives the model words, but it loses the
  slang reading and the emoji's identity as a single unit.

Our design takes the two ideas that matter: a dedicated representation per emoji
codepoint initialised from its name (emoji2vec idea), and composition-focused
adversarial augmentation with a held-out test suite (Hatemoji idea), adapted to
Hindi, Marathi, Kannada and Bengali.

## 3. Design

`fairmod_emoji.py`

1. **Codepoint normalisation.** Strip variation selectors (U+FE0F) and skin-tone
   modifiers, so ❤ and ❤️, or 👍 and 👍🏽, are one identity.
2. **Segmentation.** Each emoji is separated with spaces. `🍆💦` becomes two tokens, so
   the transformer's attention can learn the sequence pattern.
3. **Hybrid vocabulary.** 601 emoji (every emoji seen 3 or more times in training, plus a
   curated slang lexicon) get a new token each. Rare emoji are replaced by
   their Unicode name in brackets, for example `(flushed face)`, so the model still reads
   their meaning through ordinary subwords.
4. **Semantic initialisation.** Each new token's embedding starts as the mean MuRIL
   embedding of its CLDR name, plus a slang gloss for innuendo and insult emoji
   (🍆 "eggplant penis sexual", 🐷 "pig insult"). The model starts from what the
   codepoint *means*, not from a random vector or from how the emoji looks.

`emoji_augment.py`: augmentation that forces the model to learn *composition and
context*, not "this emoji is bad":

| Functionality | Example | Label |
|---|---|---|
| benign emoji on a neutral comment | `आप बहुत प्यारे हो 🙏🌹` | normal |
| sexual composition on a neutral comment | `आप बहुत प्यारे हो 🍆💦` | abusive |
| literal use of an ambiguous emoji | `आज बैंगन की सब्जी बनाई 🍆` | normal |
| targeted insult | `तू 🐷 है` | abusive |
| minimal pair | `तू ❤️ है` | normal |
| insult or violence emoji | `nice video 🖕`, `🔪🩸` | abusive |
| emoji-only | `🍆💦👅` / `🎂🎉😊` | abusive / normal |

Every composition, insult emoji and template is split into **train** and
**held-out** sets. The held-out ones (for example 🍑💦, 🥒💦, 🐖, 🦍, 🪓) never
appear in training. They are used only in the test suite, which is built on
*validation* comments.

`04_emoji_finetune.py`: loads the existing checkpoint, adds the tokens, then runs
1 epoch over the original train split plus the augmentation (bf16, lr 2e-5, class-weighted).
It took about 5.5 minutes on the RTX 5070 Ti.

## 4. Results (`results/emoji_results.json`)

| Model | Val macro-F1 | Val F1 (emoji comments) | Emoji suite acc. | Held-out sexual comps | Held-out targeted insults | Emoji-only abusive |
|---|---|---|---|---|---|---|
| Original MuRIL | 0.8773 | 0.8466 | 47.9% | 15.2% | 40.0% | 0% |
| Original + demojize at inference | 0.8776 | 0.8462 | 54.0% | 18.2% | 70.0% | 10% |
| + emoji tokens, name-init only (no training) | 0.8794 | 0.8554 | 75.2% | 82.3% | 75.0% | 95% |
| **Emoji-aware (fine-tuned)** | **0.8813** | **0.8576** | **94.9%** | **98.6%** | **100%** | **100%** |

Per-language val macro-F1 for the emoji-aware model: hi 0.863, kn 0.869, mr 0.916, bn 0.897.
None of the four languages got worse (original: hi 0.862, kn 0.862, mr 0.911, bn 0.896).

Notes:
- Name initialisation alone, before any training, already lifts held-out sexual
  compositions from 15% to 82%. This is direct evidence that the model is reading the
  codepoints' meaning.
- Literal uses (🍆 in a recipe, 💦 for rain) stay normal: 100% on held-out
  literal templates.
- The emoji suite is synthetic and template-based. It shows that the capability exists, but it
  does not measure real-world prevalence. A native-speaker check of real emoji
  comments is the next step.

## 5. Run it

```powershell
python 04_emoji_finetune.py          # trains -> checkpoints/muril_emoji/final
python emoji_demo.py                 # side-by-side table
python emoji_demo.py --ui            # Gradio page, http://localhost:7861
$env:MODEL_ID = 'checkpoints/muril_emoji/final'; python app.py   # main app on the new model
```

`fairmod_explain.py` picks up `emoji_config.json` from the checkpoint folder
automatically. Older checkpoints behave exactly as before. Integrated Gradients
now scores each emoji separately. For `आप बहुत प्यारे हो 🍆💦`, the top word is 🍆.
