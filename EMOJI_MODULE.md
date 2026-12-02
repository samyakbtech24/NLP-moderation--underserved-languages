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

## 4b. Real-data evaluation (`05_emoji_eval_real.py`, `results/emoji_eval_real_v2.json`)

The suite above is synthetic. These numbers come from **real, held-out** data that
was never trained on:
- `processed/test.csv`: publisher test splits of MACD (hi, kn), MahaHate (mr) and
  Bengali HS. 4,994 of its comments contain emoji.
- **HatemojiCheck**: 3,930 English emoji-hate test cases.
- **HatemojiBuild test**: 593 real adversarial emoji-hate examples, written by annotators.

The Hatemoji datasets (CC BY 4.0) are gated on Hugging Face, so `fetch_hatemoji.py`
pulls the copy on the authors' GitHub instead.

| Model | FairMod test F1 (all) | FairMod test F1 (with emoji) | HatemojiCheck F1 | HatemojiBuild test F1 |
|---|---|---|---|---|
| Original MuRIL (`muril_pooled`) | 0.8765 | 0.8470 | 0.524 | 0.531 |
| Emoji-aware v1 (`muril_emoji`) | **0.8789** | **0.8549** | 0.591 | 0.534 |
| v2: v1 + HatemojiBuild train (`muril_emoji_v2`) | 0.8759 | 0.8495 | **0.708** | **0.612** |

Macro-F1 per language on test comments **with emoji** (n = hi 1,668, kn 2,353, mr 761, bn 212):

| Model | hi | kn | mr | bn |
|---|---|---|---|---|
| Original | 0.837 | 0.824 | 0.906 | **0.905** |
| Emoji-aware v1 | **0.848** | **0.832** | **0.926** | 0.851 |
| v2 | 0.837 | 0.829 | 0.922 | 0.846 |

Reading:
- v1 improves real emoji comments in Hindi, Kannada and Marathi, and raises
  abusive precision on emoji comments from 0.81 to 0.84. Bengali emoji comments get
  worse, but there are only 212 of them, the smallest subset by far. That is the
  honest weak spot to look at next.
- v2 adds real English emoji-hate data. It brings HatemojiCheck from 0.52 to 0.71 and
  HatemojiBuild from 0.53 to 0.61, with Indic performance back to about the original level.
  This is a trade-off: v1 is the better Indic moderator, and v2 is the better
  general emoji-hate detector.
- The app now defaults to v3 (section 4c).

## 4c. v3: Hinglish script + implicit sexual solicitation (FINAL model)

Probing `photo bhej na 🍑💦` (caught by v1) against `neeche ka photo bhej na🤳`
(missed by every model) exposed two gaps that had nothing to do with emoji:
1. **Script gap.** The Hindi and Marathi training data is almost all Devanagari. The model had
   seen `नीचे का भी दिखा दो` labelled abusive, but never its romanised spelling. On a
   romanised copy of the real test set, the original model drops from 0.877 to 0.757.
   (The original tokenizer also swallowed `na🤳` into one `[UNK]`. The emoji module fixes that split.)
2. **Pattern gap.** Implicit solicitation, meaning a request plus a euphemism with no slur, is almost
   absent from the datasets. Even `apni nangi photo bhej` scored 0.11.

`romanize_augment.py` adds two things. It makes 20k romanised (Hinglish) copies of real
Devanagari comments, which keep their real labels. It also adds request × euphemism minimal pairs
(`neeche ka photo bhej` is abusive; `group ka photo bhej` is normal) in hi, mr, kn and bn, and holds out
euphemisms, request phrasings and objects for testing. `07_emoji_finetune_v3.py` continues from v2
(about 5 minutes).

| Model | FairMod test | Romanised test | Held-out solicitation | HatemojiCheck | HatemojiBuild |
|---|---|---|---|---|---|
| Original MuRIL | **0.877** | 0.757 | 0.674 | 0.524 | 0.531 |
| v1 | **0.879** | 0.754 | 0.496 | 0.591 | 0.534 |
| v2 | 0.876 | 0.753 | 0.565 | 0.708 | **0.612** |
| **v3 (final, app default)** | 0.876 | **0.837** | **0.837** | **0.719** | 0.605 |

Probes with v3: `neeche ka photo bhej na🤳` 1.00, `apni nangi photo bhej` 1.00, `photo bhej na 🍑💦` 1.00,
`bhai group ka photo bhej na🤳` 0.00, `aaj baingan ki sabzi 🍆` 0.00. v1 wrongly flagged that last one at 1.00,
because its literal-food templates were Devanagari only.

Honest caveats:
- `neeche ka` itself is one of the training euphemisms, so that probe is *not* held out.
  The held-out solicitation column (unseen euphemisms such as `kapde utaar ke` and `towel wali`)
  is the fair number.
- The romanised test was made with the same transliterator used for training, so it
  rewards matching that spelling style. Real Hinglish is messier.
- On the original Devanagari test set, v3 is level with the original model (0.876 vs 0.877) and slightly
  below v1 (0.879). Abusive recall on emoji comments is lower (0.80 vs 0.85) and precision higher.
  We accept this trade for the large gains in robustness.

## 5. Run it

```powershell
python 04_emoji_finetune.py          # trains -> checkpoints/muril_emoji/final
python fetch_hatemoji.py             # real emoji-hate data -> external/
python 05_emoji_eval_real.py         # real held-out evaluation
python 06_emoji_finetune_real.py     # v2 -> checkpoints/muril_emoji_v2/final
python 07_emoji_finetune_v3.py       # v3 (final) -> checkpoints/muril_emoji_v3/final
python emoji_demo.py                 # side-by-side table
python emoji_demo.py --ui            # Gradio page, http://localhost:7861
python app.py                        # main app, loads muril_emoji_v3 by default
```

`fairmod_explain.py` picks up `emoji_config.json` from the checkpoint folder
automatically. Older checkpoints behave exactly as before. Integrated Gradients
now scores each emoji separately. For `आप बहुत प्यारे हो 🍆💦`, the top word is 🍆.
