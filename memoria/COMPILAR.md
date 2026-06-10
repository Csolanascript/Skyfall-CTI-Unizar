# Compilar la memoria

## Requisitos

| Herramienta | Instalación |
|---|---|
| BasicTeX 2026 | `brew install --cask basictex` |
| Inkscape 1.x | `brew install --cask inkscape` |
| Paquetes LaTeX | ver abajo |

### Paquetes tlmgr necesarios

```bash
sudo tlmgr update --self
sudo tlmgr install \
  biblatex biblatex-ieee \
  latexmk carlito svg \
  cleveref glossaries glossaries-extra \
  algorithm2e catchfile ifoddpage relsize \
  titlesec csquotes multirow transparent tools
```

## Compilar (recomendado)

Desde el directorio `memoria/`:

```bash
latexmk -xelatex -shell-escape -interaction=nonstopmode TFG-SkyfallCTI.tex
```

El PDF resultante es `TFG-SkyfallCTI.pdf`.

## Compilación manual (si latexmk no está disponible)

Desde el directorio `memoria/`. El orden importa:

```bash
# 1. Primera pasada — genera .aux y .bcf
xelatex --shell-escape TFG-SkyfallCTI.tex

# 2. Bibliografía (bibtex, NO biber — ver Notas)
bibtex TFG-SkyfallCTI

# 3. Glosario y lista de acrónimos
makeglossaries TFG-SkyfallCTI

# 4-5. Segunda y tercera pasada — resuelve referencias cruzadas y números de página
xelatex --shell-escape TFG-SkyfallCTI.tex
xelatex --shell-escape TFG-SkyfallCTI.tex
```

## Limpiar archivos auxiliares

Si aparecen errores de BCF o referencias rotas tras cambiar la configuración:

```bash
rm -f TFG-SkyfallCTI.{bcf,bbl,aux,toc,lof,lot,lol,out,run.xml,acr,alg,glg,gls,xdv}
latexmk -xelatex -shell-escape -interaction=nonstopmode TFG-SkyfallCTI.tex
```

O con latexmk:

```bash
latexmk -C
latexmk -xelatex -shell-escape -interaction=nonstopmode TFG-SkyfallCTI.tex
```

## Notas

- **`--shell-escape` es obligatorio** — el paquete `svg` llama a Inkscape en tiempo de compilación para convertir los diagramas C4.
- **Backend bibtex, no biber** — la versión de biber de brew (2.21) es incompatible con el biblatex que BasicTeX 2026 instala internamente. El `.tex` usa `backend=bibtex` explícitamente.
- **Inkscape debe estar en el PATH** — BasicTeX busca `inkscape` en `/usr/local/bin` y `/opt/homebrew/bin`. Verificar con `which inkscape`.
- Los SVGs de los diagramas C4 están en `img/` y se incluyen con `\includesvg`; Inkscape los convierte a PDF+EPS en `svg-inkscape/` durante la primera compilación.
