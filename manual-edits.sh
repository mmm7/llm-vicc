#!/bin/bash

uv run jokes edit 93 --text $'Why did the math book start a fight?\n\nBecause someone claimed it had an infinite number of problems!'
uv run jokes edit 19 --text "Miért nevet a tükör? – Mert a “kép‑kép” viccelés!"

# xmas-hu: olmo2-13b answered with essays, llama3.2-3b with a number puzzle and incoherent stories.
# Excluded, except the shortest essay (#87) and one mini-story (#59), kept for fun.
uv run jokes exclude 86 88 89 90 -r "essay, not a joke"
uv run jokes exclude 56 57 58 60 -r "number puzzle / incoherent, not a joke"
