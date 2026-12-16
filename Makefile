.PHONY: check key

check:
	python -c "import pathlib; [print(p) for p in sorted(pathlib.Path('.').rglob('*')) if p.is_file() and '.git' not in p.parts]"

key:
	python evals/answer_key.py
