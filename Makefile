.PHONY: demo test clean

demo:
	python -m onchain_accounting demo

test:
	python -m unittest discover -s tests -v

clean:
	rm -f data/onchain_accounting.db