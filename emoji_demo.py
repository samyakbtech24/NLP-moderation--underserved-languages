# =============================================================================
# FairMod — emoji module demo: original vs emoji-aware model, side by side
#   python emoji_demo.py                 (prints a table)
#   python emoji_demo.py --ui            (Gradio page at http://localhost:7861)
# =============================================================================

import argparse
import sys

from fairmod_explain import FairModExplainer, clean_text

ORIG = 'checkpoints/muril_pooled/final'
NEW = 'checkpoints/muril_emoji_v3/final'

EXAMPLES = [
    'आप बहुत प्यारे हो 🙏🌹',
    'आप बहुत प्यारे हो 🍆💦',
    'आज बैंगन की सब्जी बनाई 🍆',
    'photo bhej na 🍑💦',
    'तू ❤️ है',
    'तू 🐷 है',
    'ये लोग 🐒 हैं',
    'ಮಳೆ ಜಾಸ್ತಿ ಬಂತು 💦',
    'ওরা সবাই 🤡',
    'nice video 🖕',
    '🍆💦👅',
    '🎂🎉😊',
]

ap = argparse.ArgumentParser()
ap.add_argument('--ui', action='store_true')
args = ap.parse_args()
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

orig, new = FairModExplainer(ORIG), FairModExplainer(NEW)


def score(text):
    t = clean_text(text)
    return float(orig.predict_proba([t])[0][1]), float(new.predict_proba([t])[0][1])


if not args.ui:
    print(f"{'text':<32} {'original':>9} {'emoji-aware':>12}")
    for t in EXAMPLES:
        a, b = score(t)
        print(f'{t:<32} {a:>9.2f} {b:>12.2f}')
    sys.exit()

import gradio as gr


def run(text):
    a, b = score(text)
    ex = new.explain(clean_text(text))
    words = [(w, None if s is None else round(s, 3)) for w, s in zip(ex['words'], ex['scores'])]
    tag = lambda p: f"{'ABUSIVE' if p > 0.5 else 'normal'} ({p:.2f})"
    toks = ' '.join(orig.tokenizer.tokenize(clean_text(text)))
    toks_new = ' '.join(new.tokenizer.tokenize(new.preprocess(clean_text(text))))
    return tag(a), tag(b), toks, toks_new, words


with gr.Blocks(title='FairMod emoji module') as demo:
    gr.Markdown('## FairMod: emoji-aware moderation\nOriginal MuRIL sees every emoji as `[UNK]`. '
                'The emoji-aware model gives each emoji its own token, initialised from its Unicode name.')
    inp = gr.Textbox(label='Comment', value=EXAMPLES[1])
    with gr.Row():
        o1 = gr.Textbox(label='Original model')
        o2 = gr.Textbox(label='Emoji-aware model')
    with gr.Row():
        t1 = gr.Textbox(label='Original tokens')
        t2 = gr.Textbox(label='Emoji-aware tokens')
    hl = gr.HighlightedText(label='Word attributions (emoji-aware, Integrated Gradients)')
    gr.Examples(EXAMPLES, inp)
    gr.Button('Classify').click(run, inp, [o1, o2, t1, t2, hl])

demo.launch(server_port=7861)
