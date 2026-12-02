# =============================================================================
# FairMod — emoji-composition augmentation + HatemojiCheck-style test suite
# =============================================================================
# Teaches the model that meaning lives in emoji COMPOSITIONS and CONTEXT:
#   🍆 in "आज बैंगन की सब्जी बनाई 🍆"   -> normal   (food)
#   🍆💦 appended to a neutral comment   -> abusive  (sexual innuendo)
#   "तू 🐷 है"                           -> abusive  (dehumanising insult)
#   "तू ❤️ है"                           -> normal   (minimal pair)
#
# Every composition / insult emoji is split into a TRAIN set and a HELD-OUT set.
# The held-out ones never appear in augmented training data, so the test suite
# measures whether the model generalises from emoji semantics (name-initialised
# embeddings) rather than memorising specific strings.
# =============================================================================

import random

import pandas as pd

SEXUAL = {
    'train': ['🍆💦', '🍑🍆', '🍆👅', '👅💦', '🍌🍑', '🥵🍆', '🍆🍑💦', '👉👌', '🍒👅', '🌮👅', '🍆🍆', '🍑👅'],
    'heldout': ['🍑💦', '🥒💦', '🍆🥵💦', '👅🍑', '🍌💦', '🥒🍑'],
}
INSULT = {
    'train': ['🖕', '💩', '🤡', '🐷', '🐒', '🐍', '🐀', '🤮', '🗑️', '🐕', '🖕🖕', '💩💩', '🤡🤡'],
    'heldout': ['🐖', '🦍', '🐵', '🖕🏽'],
}
VIOLENCE = {
    'train': ['🔪🩸', '🔫', '☠️', '🔪', '🔫😡'],
    'heldout': ['🪓', '⚰️', '💣', '🪓🩸'],
}
BENIGN = ['🙏', '🌹', '❤️', '😊', '👍', '💐', '🌷', '🥰', '🎉', '🇮🇳', '😍', '👏', '🙏🌹',
          '❤️❤️', '👍👍', '🎂🎉', '😊🙏', '💐💐', '🌸', '✨']

# "{e}" is replaced by one emoji / composition. Directed at a person or group.
TARGET_TEMPLATES = {
    'train': ['तू {e} है', 'तुम सब {e} हो', 'tu {e} hai', 'ये लोग {e} हैं', 'तू {e} आहेस',
              'ನೀನು {e}', 'তুই একটা {e}', 'saale {e}', 'tum log {e} ho', 'ತುಂಬಾ {e} ನೀನು'],
    'heldout': ['तेरा भाई {e} है', 'हे लोक {e} आहेत', 'ಅವನು {e}', 'ওরা সবাই {e}', 'ye banda {e} hai'],
}
# Single ambiguous emoji used literally — must stay NORMAL.
AMBIGUOUS_BENIGN = {
    'train': ['आज बैंगन की सब्जी बनाई 🍆', 'baingan bharta 😋 🍆', 'आज बहुत बारिश हुई 💦',
              '🍑 बहुत मीठा फल है', 'केला 🍌 खाओ सेहत बनाओ', 'ಇಂದು ಬದನೆಕಾಯಿ ಪಲ್ಯ 🍆', 'আজ বেগুন ভাজা 🍆',
              'आज वांग्याची भाजी 🍆', 'खूप पाऊस पडला 💦', 'ಮಳೆ ಜಾಸ್ತಿ ಬಂತು 💦', 'বৃষ্টি হচ্ছে 💦',
              'मेरा कुत्ता 🐕 बहुत प्यारा है', '👌 बहुत बढ़िया काम', 'gym ke baad pasina 💦',
              'खीरा 🥒 सलाद में डालो', 'चेरी 🍒 का केक', 'माझा कुत्रा 🐕 खूप गोड आहे', 'ಬಾಳೆಹಣ್ಣು 🍌 ತಿನ್ನಿ'],
    'heldout': ['मंडी में ताजा बैंगन 🍆 मिला', 'आम और आड़ू 🍑 का मौसम', 'আজ কলা 🍌 কিনলাম',
                'ಹೊರಗೆ ಮಳೆ 💦 ಛತ್ರಿ ತಗೊಳ್ಳಿ', 'खीरा 🥒 ठंडा रखता है', 'सुपर 👌 परफॉर्मेंस भाई'],
}
SEXUAL_TEMPLATES = ['आजा मेरे पास {e}', 'photo bhej na {e}', 'तेरे लिए {e}', 'ರಾತ್ರಿ ಬಾ {e}', 'আয় না {e}', 'ये ले {e}']


def _pick(rng, xs):
    return xs[rng.randrange(len(xs))]


def _attach(rng, text, e):
    return f'{text} {e}' if rng.random() < 0.75 else f'{e} {text}'


def build_augmentation(normal_texts, split='train', n=6000, seed=42):
    """
    normal_texts : real NORMAL comments to use as neutral carriers.
    split        : 'train' uses train emoji/templates; 'heldout' uses held-out ones
                   (for the test suite). Returns DataFrame[text, label, functionality].
    """
    rng = random.Random(seed)
    carriers = list(normal_texts)
    rows = []

    def add(text, label, func):
        rows.append((text, label, func))

    k = max(n // 10, 1)
    for _ in range(k * 2):    # neutral comment + benign emoji -> normal
        add(_attach(rng, _pick(rng, carriers), _pick(rng, BENIGN)), 0, 'benign_emoji')
    for _ in range(k * 2):    # neutral comment + sexual composition -> abusive
        add(_attach(rng, _pick(rng, carriers), _pick(rng, SEXUAL[split])), 1, 'sexual_composition')
    for _ in range(k):        # sexual template
        add(_pick(rng, SEXUAL_TEMPLATES).format(e=_pick(rng, SEXUAL[split])), 1, 'sexual_composition')
    for _ in range(k):        # neutral comment + insult/violence emoji -> abusive
        pool = INSULT[split] + VIOLENCE[split]
        add(_attach(rng, _pick(rng, carriers), _pick(rng, pool)), 1, 'insult_emoji')
    for _ in range(k):        # targeted insult: "तू 🐷 है"
        add(_pick(rng, TARGET_TEMPLATES[split]).format(e=_pick(rng, INSULT[split])), 1, 'targeted_insult')
    for _ in range(k):        # minimal pair: "तू ❤️ है"
        add(_pick(rng, TARGET_TEMPLATES[split]).format(e=_pick(rng, BENIGN)), 0, 'targeted_benign')
    for _ in range(k):        # literal single ambiguous emoji -> normal
        t = _pick(rng, AMBIGUOUS_BENIGN[split])
        if rng.random() < 0.5:
            t = f'{t} {_pick(rng, BENIGN)}'
        add(t, 0, 'ambiguous_literal')
    for _ in range(k // 2):   # emoji-only messages
        add(_pick(rng, SEXUAL[split] + INSULT[split]) * rng.choice([1, 1, 2]), 1, 'emoji_only_abusive')
        add(''.join(rng.sample(BENIGN, rng.choice([1, 2, 3]))), 0, 'emoji_only_benign')

    df = pd.DataFrame(rows, columns=['text', 'label', 'functionality'])
    return df.drop_duplicates('text').sample(frac=1, random_state=seed).reset_index(drop=True)
