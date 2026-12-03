# Download HatemojiBuild + HatemojiCheck (Kirk et al., NAACL 2022, CC BY 4.0) from the
# authors' GitHub (the HF copies are gated) into external/ as text,label CSVs.
import os
import pandas as pd

BASE = 'https://raw.githubusercontent.com/HannahKirk/Hatemoji/main/'
os.makedirs('external', exist_ok=True)
c = pd.read_csv(BASE + 'HatemojiCheck/test.csv')
c = c[c.included_in_test_suite == 1].rename(columns={'label_gold': 'label'})
c[['text', 'label', 'functionality']].to_csv('external/hatemojicheck_test.csv', index=False)
for s in ['train', 'validation', 'test']:
    d = pd.read_csv(BASE + f'HatemojiBuild/{s}.csv').rename(columns={'label_gold': 'label'})
    d[['text', 'label', 'type']].to_csv(f'external/hatemojibuild_{s}.csv', index=False)
print('saved to external/')
