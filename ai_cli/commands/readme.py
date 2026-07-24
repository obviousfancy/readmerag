"""
commands/readme.py

Subcommand: ai readme [path] [options]

Analyzes a code project with qwen2.5-coder and writes the README with
agente-personal, using RAG memory ('projects' collection) for context from
previous related analyses.
"""

import json
import os
import subprocess
import sys
import urllib.request

OLLAMA_URL = "http://localhost:11434/api/chat"
CODER_MODEL = "qwen2.5-coder:14b"
INSTRUCT_MODEL = "readme-writer"

CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".c", ".cpp", ".h", ".hpp",
    ".java", ".go", ".rs", ".rb", ".php", ".sh", ".yaml", ".yml",
    ".json", ".toml", ".ino", ".md", ".cfg", ".conf",
}

IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", "venv", ".venv",
    "build", "dist", ".idea", ".vscode", "target", "vendor",
}

MAX_FILE_CHARS = 6000
MAX_TOTAL_CHARS = 60000


def _call_ollama(model, system, prompt):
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


def _get_git_log(project_path):
    try:
        result = subprocess.run(
            ["git", "log", "--oneline", "-20"],
            cwd=project_path, capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return "(not a git repository, or no history)"


def _build_tree(project_path):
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


def _collect_code_contents(project_path):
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
                content = content[:MAX_FILE_CHARS] + "\n...[truncated]..."
            entry = f"\n--- File: {rel_path} ---\n{content}\n"
            if total_chars + len(entry) > MAX_TOTAL_CHARS:
                collected.append("\n...[more files omitted due to context limit]...")
                return collected
            collected.append(entry)
            total_chars += len(entry)
    return collected


def add_subparser(subparsers):
    p = subparsers.add_parser(
        "readme",
        help="Analyze a code project and generate its README using local AI.",
    )
    p.add_argument("path", nargs="?", default=".", help="Project path (default: current directory)")
    p.add_argument("--output", default="README_generado.md", help="Output filename")
    p.add_argument("--instruction", default="", help="Extra instruction to focus the README")
    p.add_argument(
        "--template",
        default="",
        help="Path to a .md template file. The generated README will follow its structure/sections.",
    )
    p.set_defaults(func=run)


def run(args):
    from rag_memory import save_memory, search_memory

    project_path = os.path.abspath(args.path)
    if not os.path.isdir(project_path):
        print(f"Error: '{project_path}' is not a valid folder.")
        sys.exit(1)

    template_content = ""
    if args.template:
        template_path = os.path.abspath(os.path.expanduser(args.template))
        if not os.path.isfile(template_path):
            print(f"Error: template file '{template_path}' does not exist.")
            sys.exit(1)
        with open(template_path, "r", encoding="utf-8") as f:
            template_content = f.read()
        print(f"Using template: {template_path}")

    print(f"Analyzing project at: {project_path}")
    print("Collecting file structure...")
    tree = _build_tree(project_path)

    print("Reading git history (if any)...")
    git_log = _get_git_log(project_path)

    print("Reading relevant code file contents...")
    code_blob = "".join(_collect_code_contents(project_path))

    print(f"Collection complete: {len(code_blob)} chars of code, {len(tree.splitlines())} lines of structure.")

    print("\nChecking memory for similar previously analyzed projects...")
    project_name = os.path.basename(project_path)
    memories = search_memory("projects", query=project_name + " " + tree[:200], n=2)
    previous_context = ""
    if memories:
        print(f"Found {len(memories)} related previous analyses, will be used as extra context.")
        parts = [
            f"[Previous analysis of '{m['metadata'].get('project', 'unknown')}']:\n{m['text'][:1500]}"
            for m in memories
        ]
        previous_context = "\n\n".join(parts)
    else:
        print("No related previous analyses found (empty memory or no matches).")

    print(f"\nAnalyzing with {CODER_MODEL} (this may take a few minutes)...")
    coder_system = (
        "You are a technical code analyst. You receive the structure and contents of files "
        "from a software project. Your task is to produce a clear technical analysis: what the "
        "project does, how it's organized, what technologies/languages it uses, how it seems to "
        "build or run, and any detail relevant for someone who needs to document it. "
        "Do not write the final README, only the technical analysis it will be based on."
    )
    coder_prompt = (
        f"Project structure:\n{tree}\n\n"
        f"Git history (latest commits):\n{git_log}\n\n"
        f"Code file contents:\n{code_blob}\n\n"
    )
    if previous_context:
        coder_prompt += (
            f"Context from previous related project analyses (may or may not be relevant, "
            f"only use it if it genuinely applies, don't force connections):\n{previous_context}\n\n"
        )
    coder_prompt += "Give me the technical analysis of the project."

    analysis = _call_ollama(CODER_MODEL, coder_system, coder_prompt)
    print("Technical analysis ready.")

    print(f"\nWriting README with {INSTRUCT_MODEL}...")
    instruct_system = (
        "Genera el README.md a partir del siguiente análisis técnico. Escribe únicamente "
        "el contenido del README en Markdown, sin comentarios adicionales antes o después."
    )
    instruct_prompt = f"Análisis técnico del proyecto:\n{analysis}\n\n"
    if template_content:
        instruct_prompt += (
            f"Template a seguir EXACTAMENTE (mismas secciones, mismo orden, mismo estilo de "
            f"encabezados). Rellena cada sección con la información del análisis técnico. "
            f"Si una sección del template no aplica o no hay información suficiente, indícalo "
            f"brevemente en esa sección en vez de inventar contenido o eliminarla:\n\n"
            f"{template_content}\n\n"
        )
    if args.instruction:
        instruct_prompt += f"Instrucción adicional del usuario: {args.instruction}\n\n"
    instruct_prompt += "Genera el README.md completo en Markdown."

    readme_content = _call_ollama(INSTRUCT_MODEL, instruct_system, instruct_prompt)
    print("README generated.")

    save_memory(
        "projects", text=analysis,
        metadata={"project": project_name, "path": project_path},
    )
    print("Analysis saved to memory ('projects' collection) for future reference.")

    output_path = os.path.join(project_path, args.output)
    if os.path.exists(output_path):
        answer = input(f"\nFile '{output_path}' already exists. Overwrite? [y/N]: ").strip().lower()
        if answer != "y":
            print("Cancelled. Nothing was overwritten.")
            print("\n--- Generated content (not saved) ---\n")
            print(readme_content)
            return

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(readme_content)

    print(f"\nDone. README saved at: {output_path}")
