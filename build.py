# -*- coding: utf-8 -*-
"""report.md + template.html → index.html，X3（根目錄）和 X1（x1/）都做。改報告或樣板後才需要重跑；需要 pip install markdown"""
import markdown, re, os
for d in ('.', 'x1'):
    p = lambda f: os.path.join(d, f)
    h = markdown.markdown(open(p('report.md'), encoding='utf-8').read(), extensions=['tables', 'sane_lists']); h = re.sub(r'(<table>.*?</table>)', r'<div class="scroll">\1</div>', h, flags=re.S)
    open(p('index.html'), 'w', encoding='utf-8').write(open(p('template.html'), encoding='utf-8').read().replace('{{REPORT}}', h))
