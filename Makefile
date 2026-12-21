.PHONY: check
check:
	twine check $(wildcard dist/*.whl dist/*.tar.gz)
