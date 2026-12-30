.PHONY: all test test-python test-rust bench verify doc doc-python doc-rust figures whitepaper clean clean-python clean-rust

all: test verify

test: test-python test-rust

test-python:
	python3 -B -m unittest -v test_cisse.py
	python3 -B -m unittest -v test_cisse_ai.py
	python3 -B local_host_example.py
	python3 -B ai_agent_example.py

test-rust:
	cd rust && cargo test

bench:
	python3 -B benchmarks/run_benchmarks.py

verify:
	python3 -B verify_artifacts.py

figures:
	python3 -B generate_figures.py

whitepaper: figures
	lualatex -interaction=nonstopmode cisse_v1_0_0_academic_specification_whitepaper.tex
	lualatex -interaction=nonstopmode cisse_v1_0_0_academic_specification_whitepaper.tex

doc: doc-python doc-rust

doc-python:
	python3 -B -m pydoc cisse_python_ref_implementation_v1_0_0

doc-rust:
	cd rust && cargo doc --no-deps

clean-python:
	find . -path ./rust/target -prune -o -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name ".mypy_cache" -o -name ".ruff_cache" -o -name "htmlcov" \) -exec rm -rf {} +
	find . -path ./rust/target -prune -o -type f \( -name "*.pyc" -o -name "*.pyo" -o -name "*.pyd" -o -name ".coverage" -o -name "*.cisse.tmp" \) -exec rm -f {} +

clean-rust:
	cd rust && cargo clean

clean: clean-python clean-rust
