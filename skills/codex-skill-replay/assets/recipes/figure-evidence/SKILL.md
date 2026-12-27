---
name: figure-evidence
description: Locate figure numbers, citations and evidence in a paper. Use for planning figures from PDF text, DOCX, Markdown, TeX or plain text.
---

Run from this skill folder. Add `--index` for figure numbers and reference locations only.

```sh
python -I -B -X utf8 scripts/evidence.py PAPER --budget 4000
```

PDF needs pypdf and a text layer. L is a line, P a paragraph in Word body XML, p a PDF page. Check omitted and clipped counts. The parser can miss figures, formulas, tables and multiline captions. Review the source and its neighboring text before deciding what to draw.

For each proposal, distinguish existing figures from new ones and cite the relevant location. Check units, variables and uncertainty. Flag missing data instead of inventing curves or values. For full review, read the complete material separately. Keep source material local unless sharing is authorized.
