# Instalar `analiza-proyecto` como comando de terminal

## 1. Copiar el script a tu máquina

```bash
mkdir -p ~/Documents/Agent/cli
# copia analiza_proyecto.py dentro de ~/Documents/Agent/cli/
```

## 2. Dar permisos de ejecución

```bash
chmod +x ~/Documents/Agent/cli/analiza_proyecto.py
```

## 3. Crear un enlace simbólico para poder llamarlo como comando corto

```bash
sudo ln -s ~/Documents/Agent/cli/analiza_proyecto.py /usr/local/bin/analiza-proyecto
```

Esto crea el comando `analiza-proyecto` disponible desde cualquier carpeta de tu sistema, sin tener que escribir la ruta completa cada vez.

## 4. Probarlo

Párate en cualquier proyecto tuyo (por ejemplo TacoSim) desde la terminal integrada de VSCode:

```bash
cd ~/Documents/obviousfancy/TacoSim
analiza-proyecto
```

Esto va a:
1. Recolectar la estructura del proyecto, el `git log`, y el contenido de archivos de código
2. Mandarlo a `qwen2.5-coder:32b` para el análisis técnico (esto puede tardar varios minutos, ya que corre parcialmente en RAM)
3. Mandar ese análisis a `agente-personal` para redactar el README final
4. Preguntarte antes de escribir/sobrescribir `README_generado.md` en esa misma carpeta

## Opciones disponibles

```bash
# Analizar una carpeta específica sin moverte a ella
analiza-proyecto /home/obviousfancy/Documents/obviousfancy/TacoSim

# Cambiar el nombre del archivo de salida
analiza-proyecto --output README.md

# Darle una instrucción específica de enfoque
analiza-proyecto --instruccion "Enfócate en cómo compilar el firmware para el Ender 3"
```

## Nota sobre tiempos

Como `qwen2.5-coder:32b` excede tu VRAM (19 GB en una GPU de 12 GB) y hace offload parcial a RAM, el paso de análisis técnico puede tardar bastante en proyectos grandes — es normal, ten paciencia la primera vez que lo pruebes con un proyecto real. Si sientes que es demasiado lento para tu flujo de trabajo diario, se puede evaluar cambiar el analizador a `qwen2.5-coder:3b` para iteración rápida, y reservar el `32b` solo para el análisis final.

## Nota sobre seguridad

Este script tiene **acceso de lectura a cualquier carpeta que le indiques**, y solo pide confirmación antes de **sobrescribir un archivo existente** en la carpeta del proyecto. No ejecuta comandos del sistema por su cuenta — solo lee archivos de código y escribe el README resultante.
