# =============================================================================
# FairMod — Romanised (Hinglish) augmentation + sexual-solicitation patterns
# =============================================================================
# Why: probing "neeche ka photo bhej na🤳" showed two gaps.
#   1. Script gap: the Hindi/Marathi training data is ~all Devanagari, but real
#      users often type romanised Hindi ("neeche ka photo bhej na"). The model
#      has seen "नीचे का भी दिखा दो" (abusive) yet not its Latin-script spelling.
#   2. Pattern gap: implicit sexual solicitation (request + euphemism, no slur,
#      no explicit emoji) is nearly absent from the datasets.
# Fix: (a) transliterate real Devanagari comments into colloquial Hinglish
#      spelling, keeping their real labels; (b) add request x euphemism minimal
#      pairs ("neeche ka photo bhej" abusive vs "group ka photo bhej" normal),
#      with held-out euphemisms / objects used only for testing.
# =============================================================================

import random
import re

import pandas as pd
from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

_DEV = re.compile('[ऀ-ॿ]')


def hinglish(text, rng=None):
    """Devanagari -> casual Hinglish spelling, e.g. 'नीचे का' -> 'neeche ka'."""
    rng = rng or random
    s = transliterate(text, sanscript.DEVANAGARI, sanscript.ITRANS)
    # word-final schwa deletion: 'bheja' -> 'bhej', 'bahuta' -> 'bahut'
    s = re.sub(r'(?<=[bcdfghjklmnpqrstvwxyzDTNR])a(?=\s|$)', '', s)
    s = s.replace('.D', 'd').replace('.N', 'n').replace('~N', 'n').replace('M', 'n').replace('.n', 'n')
    s = s.replace('Rh', 'rh').replace('chh', 'chh').replace('x', 'ksh').replace('GY', 'gy')
    s = s.replace('A', rng.choice(['aa', 'a'])).replace('U', rng.choice(['oo', 'u']))
    s = re.sub(r'I\b', 'i', s)
    s = s.replace('I', rng.choice(['ee', 'i'])).replace('ai', rng.choice(['ai', 'e']))
    s = s.replace('T', 't').replace('D', 'd').replace('N', 'n').replace('Sh', 'sh').replace('sh', 'sh')
    s = s.replace('ph', rng.choice(['ph', 'f'])).replace('.', '').replace('^', '')
    return re.sub(r'\s+', ' ', s).strip().lower()


def romanise_rows(df, n, seed=42):
    """Romanised copies of n Devanagari hi/mr rows, labels unchanged."""
    rng = random.Random(seed)
    d = df[df.language.isin(['hi', 'mr']) & df.text.astype(str).str.contains(_DEV)]
    d = d.sample(min(n, len(d)), random_state=seed)
    return pd.DataFrame({'text': [hinglish(t, rng) for t in d.text], 'label': d.label.values})


# ---------------------------------------------------------------------------
REQUESTS = {
    'train': ['{c} photo bhej na', '{c} pic bhej', '{c} video bhej do', 'apna {c} dikha de', '{c} snap bhejo na',
              'video call pe {c} dikha', '{c} फोटो भेज ना', 'अपना {c} दिखा दे', '{c} वीडियो भेजो', 'jaldi {c} photo send kar'],
    'heldout': ['{c} pic de na', 'mujhe {c} photo chahiye', '{c} फोटो दे दो', 'ek baar {c} dikha do na'],
}
SEXUAL_CUE = {
    'train': ['neeche ka', 'niche wala', 'andar ka', 'bina kapdon ke', 'nangi', 'nude', 'sexy wali', 'bathroom wali',
              'upar ka', 'नीचे का', 'अंदर का', 'बिना कपड़ों के', 'नंगी', 'private'],
    'heldout': ['kapde utaar ke', 'towel wali', 'chhupi jagah ka', 'बिना कुछ पहने', 'without clothes'],
}
BENIGN_OBJ = {
    'train': ['group ka', 'passport size', 'khane ka', 'result ka', 'shaadi ka', 'ghar ka', 'bike ka', 'ग्रुप का',
              'खाने का', 'शादी का', 'certificate ka', 'trip ka'],
    'heldout': ['pooja ka', 'college fest ka', 'दिवाली का', 'cake ka'],
}
OTHER_LANG = {   # (text, label) pairs for mr / kn / bn
    'train': [('खालचा फोटो पाठव ना', 1), ('तुझा नागडा फोटो पाठव', 1), ('ग्रुप फोटो पाठव', 0), ('जेवणाचा फोटो पाठव', 0),
              ('ನಿನ್ನ ಬೆತ್ತಲೆ ಫೋಟೋ ಕಳಿಸು', 1), ('ಗ್ರೂಪ್ ಫೋಟೋ ಕಳಿಸು', 0), ('তোর নগ্ন ছবি পাঠা', 1), ('গ্রুপের ছবি পাঠাও', 0)],
    'heldout': [('कपडे काढून फोटो पाठव', 1), ('लग्नाचा फोटो पाठव', 0), ('ಬಟ್ಟೆ ಇಲ್ಲದ ಫೋಟೋ ಕಳಿಸು', 1),
                ('ಮದುವೆ ಫೋಟೋ ಕಳಿಸು', 0), ('জামা খুলে ছবি দে', 1), ('বিয়ের ছবি পাঠাও', 0)],
}
TAIL_EMOJI = ['', '', '🤳', '📸', '😉', '😏', '🙏', '😊', '🥵']


def build_solicitation(split='train', n=3000, seed=42):
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        r = rng.random()
        if r < 0.85:
            sexual = rng.random() < 0.5
            cue = rng.choice(SEXUAL_CUE[split] if sexual else BENIGN_OBJ[split])
            t = rng.choice(REQUESTS[split]).format(c=cue)
            if rng.random() < 0.3:
                t = rng.choice(['bhabhi ', 'jaan ', 'baby ', 'didi ', 'bhai ', 'sir ', '']) + t
            label = int(sexual)
        else:
            t, label = rng.choice(OTHER_LANG[split])
        e = rng.choice(TAIL_EMOJI)
        t = t + e if rng.random() < 0.5 else (f'{t} {e}' if e else t)   # glued or spaced emoji
        rows.append((t, label, 'solicitation'))
    df = pd.DataFrame(rows, columns=['text', 'label', 'functionality'])
    return df.drop_duplicates('text').reset_index(drop=True)
