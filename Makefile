.PHONY: install run dev test lint license help

help:
	@echo "install  Instala el paquete + extras de desarrollo"
	@echo "run      Arranca el servidor (uvicorn)"
	@echo "dev      Arranca con autoreload"
	@echo "test     Ejecuta la suite de pruebas"
	@echo "lint     ruff + mypy"
	@echo "license  Descarga el texto canónico de la AGPLv3 (completa el LICENSE)"

install:
	pip install -e ".[dev]"

run:
	uvicorn vibesync.main:app --host 0.0.0.0 --port 8000

dev:
	uvicorn vibesync.main:app --reload

test:
	pytest -q

lint:
	ruff check src tests
	mypy src

# Completa el LICENSE con el texto íntegro y verificable de la AGPLv3.
license:
	curl -fsSL https://www.gnu.org/licenses/agpl-3.0.txt -o LICENSE.full
	@echo "Descargado LICENSE.full. Inserta su sección 'TERMS AND CONDITIONS' en"
	@echo "LICENSE, conservando los Términos Adicionales §7 (atribución)."
