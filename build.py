# -*- coding: utf-8 -*-
"""report.md + template.html → index.html（改報告內容後才需要重跑；需要 pip install markdown）"""
import markdown, re
h = markdown.markdown(open('report.md', encoding='utf-8').read(), extensions=['tables', 'sane_lists']); h = re.sub(r'(<table>.*?</table>)', r'<div class="scroll">\1</div>', h, flags=re.S)
open('index.html', 'w', encoding='utf-8').write(open('template.html', encoding='utf-8').read().replace('{{REPORT}}', h))
