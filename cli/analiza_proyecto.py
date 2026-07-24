#!/usr/bin/env python3
"""
analiza-proyecto: CLI tipo "Claude Code" casero.

Se corre parado en la carpeta de un proyecto (o pasándole una ruta) y:
  1. Recolecta estructura + git log + contenido de archivos de código relevantes.
  2. Manda ese contexto al modelo CODER (qwen2.5-coder:32b) para un análisis técnico.
  3. Manda ese análisis al modelo INSTRUCT (agente-personal) para redactar el README final.
  4. Pregunta confirmación antes de escribir/sobrescribir el archivo de salida.

Uso:
  python3 analiza_proyecto.py                  # analiza el directorio actual
  python3 analiza_proyecto.py /ruta/al/proyecto
  python3 analiza_proyecto.py --output README_generado.md
  python3 analiza_proyecto.py --instruccion "Enfócate en cómo compilar el firmware"
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.request
import fnmatch

# Módulo de memoria RAG (debe estar en el mismo directorio o en el PYTHONPATH)
sys.path.insert(0, os.path.expanduser("~/Documents/Agent/memoria_rag"))
try:
    from memoria_rag import guardar_memoria, buscar_memoria
    RAG_DISPONIBLE = True
except ImportError:
    RAG_DISPONIBLE = False

OLLAMA_URL = "http://localhost:11434/api/chat"
CODER_MODEL = "qwen2.5-coder:14b"
INSTRUCT_MODEL = "agente-personal"

# Extensiones de archivo que consideramos "código" digno de leer contenido completo.
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".c", ".cpp", ".h", ".hpp",
    ".java", ".go", ".rs", ".rb", ".php", ".sh", ".yaml", ".yml",
    ".json", ".toml", ".ino", ".md", ".cfg", ".conf",
}

# Carpetas que siempre se ignoran al recorrer el proyecto.
IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", "venv", ".venv",
    "build", "dist", ".idea", ".vscode", "target", "vendor",
}

MAX_FILE_CHARS = 6000       # tope por archivo individual para no saturar contexto
MAX_TOTAL_CHARS = 60000     # tope total del contenido recolectado


def call_ollama(model, system, prompt):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    return result.get("message", {}).get("content", "")


def get_git_log(project_path):
    try:
        result = subprocess.run(
            ["git", "log", "--oneline", "-20"],
            cwd=project_path, capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return "(no es un repositorio git, o no tiene historial)"


def build_tree(project_path):
    lines = []
    for root, dirs, files in os.walk(project_path):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".")]
        level = root.replace(project_path, "").count(os.sep)
        indent = "  " * level
        rel = os.path.relpath(root, project_path)
        label = os.path.basename(root) if rel != "." else os.path.basename(project_path)
        lines.append(f"{indent}{label}/")
        subindent = "  " * (level + 1)
        for f in files:
            lines.append(f"{subindent}{f}")
    return "\n".join(lines)


def collect_code_contents(project_path):
    collected = []
    total_chars = 0
    for root, dirs, files in os.walk(project_path):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".")]
        for fname in sorted(files):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in CODE_EXTENSIONS:
                continue
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, project_path)
            try:
                with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception:
                continue
            if len(content) > MAX_FILE_CHARS:
                content = content[:MAX_FILE_CHARS] + "\n...[truncado]..."
            entry = f"\n--- Archivo: {rel_path} ---\n{content}\n"
            if total_chars + len(entry) > MAX_TOTAL_CHARS:
                collected.append("\n...[más archivos omitidos por límite de contexto]...")
                return collected
            collected.append(entry)
            total_chars += len(entry)
    return collected


def main():
    parser = argparse.ArgumentParser(description="Analiza un proyecto y genera su README con IA local.")
    parser.add_argument("ruta", nargs="?", default=".", help="Ruta del proyecto (default: directorio actual)")
    parser.add_argument("--output", default="README_generado.md", help="Nombre del archivo de salida")
    parser.add_argument("--instruccion", default="", help="Instrucción extra para enfocar el README")
    args = parser.parse_args()

    project_path = os.path.abspath(args.ruta)
    if not os.path.isdir(project_path):
        print(f"Error: '{project_path}' no es una carpeta válida.")
        sys.exit(1)

    print(f"Analizando proyecto en: {project_path}")
    print("Recolectando estructura de archivos...")
    tree = build_tree(project_path)

    print("Leyendo historial de git (si aplica)...")
    git_log = get_git_log(project_path)

    print("Leyendo contenido de archivos de código relevantes...")
    code_contents = collect_code_contents(project_path)
    code_blob = "".join(code_contents)

    print(f"Recolección completa: {len(code_blob)} caracteres de código, {len(tree.splitlines())} líneas de estructura.")

    # --- Paso 0: buscar contexto relevante de análisis previos (RAG) ---
    contexto_previo = ""
    if RAG_DISPONIBLE:
        nombre_proyecto = os.path.basename(project_path)
        print(f"\nBuscando en memoria si hay proyectos similares analizados antes...")
        recuerdos = buscar_memoria("proyectos", query=nombre_proyecto + " " + tree[:200], n=2)
        if recuerdos:
            print(f"Se encontraron {len(recuerdos)} análisis previos relacionados, se usarán como contexto extra.")
            partes = []
            for r in recuerdos:
                proy = r["metadata"].get("proyecto", "desconocido")
                partes.append(f"[Análisis previo de '{proy}']:\n{r['texto'][:1500]}")
            contexto_previo = "\n\n".join(partes)
        else:
            print("No se encontraron análisis previos relacionados (memoria vacía o sin coincidencias).")
    else:
        print("\n(Módulo de memoria RAG no disponible, se omite ese paso)")

    # --- Paso 1: análisis técnico con el modelo CODER ---
    print(f"\nAnalizando con {CODER_MODEL} (esto puede tardar unos minutos)...")
    coder_system = (
        "Eres un analista técnico de código. Recibes la estructura y el contenido de archivos "
        "de un proyecto de software. Tu tarea es producir un análisis técnico claro: qué hace el "
        "proyecto, cómo está organizado, qué tecnologías/lenguajes usa, cómo parece compilarse o "
        "ejecutarse, y cualquier detalle relevante para alguien que necesita documentarlo. "
        "No redactes el README final, solo el análisis técnico en el que se va a basar."
    )
    coder_prompt = (
        f"Estructura del proyecto:\n{tree}\n\n"
        f"Historial de git (últimos commits):\n{git_log}\n\n"
        f"Contenido de archivos de código:\n{code_blob}\n\n"
    )
    if contexto_previo:
        coder_prompt += (
            f"Contexto de análisis previos de proyectos relacionados (puede o no ser relevante, "
            f"úsalo solo si aplica de verdad, no fuerces conexiones):\n{contexto_previo}\n\n"
        )
    coder_prompt += "Dame el análisis técnico del proyecto."
    analysis = call_ollama(CODER_MODEL, coder_system, coder_prompt)
    print("Análisis técnico listo.")

    # --- Paso 2: redacción del README con el modelo INSTRUCT ---
    print(f"\nRedactando README con {INSTRUCT_MODEL}...")
    instruct_system = (
        "Eres el asistente encargado de redactar READMEs claros y bien estructurados en Markdown, "
        "a partir de un análisis técnico ya hecho por otro proceso. Escribe en español, directo, "
        "sin relleno innecesario, con secciones claras (título, descripción, estructura, cómo usar/compilar "
        "si aplica, y cualquier nota relevante)."
    )
    instruct_prompt = (
        f"Análisis técnico del proyecto:\n{analysis}\n\n"
    )
    if args.instruccion:
        instruct_prompt += f"Instrucción adicional del usuario: {args.instruccion}\n\n"
    instruct_prompt += "Genera el README.md completo en Markdown."

    readme_content = call_ollama(INSTRUCT_MODEL, instruct_system, instruct_prompt)
    print("README generado.")

    # --- Guardar el análisis en memoria SIEMPRE que se generó, sin importar
    #     si más adelante el usuario decide no sobrescribir el README ---
    if RAG_DISPONIBLE:
        nombre_proyecto = os.path.basename(project_path)
        guardar_memoria(
            "proyectos",
            texto=analysis,
            metadata={"proyecto": nombre_proyecto, "ruta": project_path},
        )
        print("Análisis guardado en memoria (colección 'proyectos') para futuras consultas.")

    # --- Confirmación antes de escribir ---
    output_path = os.path.join(project_path, args.output)
    if os.path.exists(output_path):
        respuesta = input(
            f"\nEl archivo '{output_path}' ya existe. ¿Sobrescribir? [s/N]: "
        ).strip().lower()
        if respuesta != "s":
            print("Cancelado. No se sobrescribió nada.")
            print("\n--- Contenido generado (no guardado) ---\n")
            print(readme_content)
            sys.exit(0)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(readme_content)

    print(f"\nListo. README guardado en: {output_path}")


if __name__ == "__main__":
    main()
