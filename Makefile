.PHONY: install run run-headless figures clean

install:
	python3 -m pip install -r requirements.txt

run:
	./run.sh

run-headless:
	SIM_HEADLESS=1 ./run.sh --no-show

figures:
	SIM_HEADLESS=1 python3 example.py --no-show --out figures/simulation_echangeur.png

clean:
	rm -rf figures __pycache__ .pytest_cache
