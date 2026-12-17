.PHONY: check key eval

check:
	python -c "import pathlib; [print(p) for p in sorted(pathlib.Path('.').rglob('*')) if p.is_file() and '.git' not in p.parts]"

key:
	python evals/answer_key.py

eval:
	python evals/run_evals.py --run all
