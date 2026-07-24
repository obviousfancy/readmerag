#!/usr/bin/env python3
"""
Agente Personal - App de escritorio v2
Chat con Ollama (agente-personal) + herramientas reales:
  - Leer/escribir archivos dentro de una carpeta "workspace" (sandbox)
  - Ejecutar comandos del sistema, SIEMPRE con confirmación del usuario antes de correr

Diseño de seguridad:
  - El modelo nunca ejecuta nada directamente. Solo puede "pedir" una acción
    en un formato específico. La app parsea esa petición y decide si:
      a) es lectura/escritura de archivo dentro del sandbox -> se hace directo
      b) es un comando de sistema -> se muestra un diálogo de confirmación
         y solo se ejecuta si el usuario aprueba.
"""

import tkinter as tk
from tkinter import scrolledtext, messagebox
import urllib.request
import json
import threading
import subprocess
import os
import re

# ---------- CONFIGURACIÓN ----------
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "agente-personal"

# Carpeta sandbox: el agente solo puede leer/escribir dentro de aquí.
WORKSPACE_DIR = os.path.expanduser("~/Documents/Agent/workspace")
os.makedirs(WORKSPACE_DIR, exist_ok=True)

N8N_WEBHOOK_URLS = {
    # "resumen_dia": "http://localhost:5678/webhook/tu-webhook-id",
}

conversation_history = []

# Instrucción de sistema adicional para que el modelo sepa CÓMO pedir acciones.
# Se agrega como mensaje de sistema extra al inicio de cada llamada, sin tocar
# el SYSTEM ya definido en el Modelfile de Ollama.
TOOLS_INSTRUCTIONS = f"""
Tienes acceso a dos herramientas reales que la aplicación ejecuta por ti. Para usarlas,
responde ÚNICAMENTE con un bloque de este formato exacto, sin texto adicional antes o después:

Para leer un archivo:
[ACCION:LEER_ARCHIVO]
archivo: nombre_del_archivo.txt
[/ACCION]

Para escribir/crear un archivo (ej. un README):
[ACCION:ESCRIBIR_ARCHIVO]
archivo: nombre_del_archivo.md
contenido:
(aquí el contenido completo del archivo)
[/ACCION]

Para proponer un comando del sistema (SIEMPRE requiere confirmación del usuario, nunca se ejecuta solo):
[ACCION:COMANDO]
comando: el comando exacto que quieres correr
razon: por qué quieres correr este comando
[/ACCION]

Reglas importantes:
- Los archivos que leas o escribas viven en una carpeta restringida (workspace). No puedes acceder a rutas fuera de ella ni usar "../" para salir.
- Si el usuario solo quiere platicar u organizar ideas, responde normal en texto, SIN usar el formato de acción.
- Nunca digas que ya ejecutaste un comando o escribiste un archivo si no usaste el formato de acción correspondiente para hacerlo de verdad.
"""


def safe_path(filename):
    """Evita que el modelo se salga del sandbox con ../ o rutas absolutas."""
    filename = filename.strip()
    full_path = os.path.normpath(os.path.join(WORKSPACE_DIR, filename))
    if not full_path.startswith(os.path.normpath(WORKSPACE_DIR)):
        raise ValueError("Ruta fuera del workspace permitido.")
    return full_path


def parse_action(text):
    """Detecta si la respuesta del modelo es una acción estructurada."""
    match = re.search(r"\[ACCION:(\w+)\](.*?)\[/ACCION\]", text, re.DOTALL)
    if not match:
        return None, None
    action_type = match.group(1).strip()
    body = match.group(2).strip()
    return action_type, body


def parse_field(body, field_name, multiline=False):
    if multiline:
        m = re.search(rf"{field_name}:\s*\n?(.*)", body, re.DOTALL)
    else:
        m = re.search(rf"{field_name}:\s*(.+)", body)
    return m.group(1).strip() if m else ""


def call_ollama(prompt, on_done, include_tools_prompt=True):
    def worker():
        try:
            messages = list(conversation_history)
            if include_tools_prompt:
                messages = [{"role": "system", "content": TOOLS_INSTRUCTIONS}] + messages
            messages.append({"role": "user", "content": prompt})

            payload = {"model": MODEL_NAME, "messages": messages, "stream": False}
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                OLLAMA_URL, data=data, headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=180) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            reply = result.get("message", {}).get("content", "(sin respuesta)")

            conversation_history.append({"role": "user", "content": prompt})
            conversation_history.append({"role": "assistant", "content": reply})
            on_done(reply, error=False)
        except Exception as e:
            on_done(f"Error al conectar con Ollama: {e}", error=True)

    threading.Thread(target=worker, daemon=True).start()


def call_n8n_webhook(webhook_url, on_done):
    def worker():
        try:
            req = urllib.request.Request(webhook_url, method="POST")
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read().decode("utf-8")
            on_done(body or "Workflow ejecutado.", error=False)
        except Exception as e:
            on_done(f"Error al llamar el workflow de n8n: {e}", error=True)

    threading.Thread(target=worker, daemon=True).start()


class AgenteApp:
    def __init__(self, root):
        self.root = root
        root.title("Agente Personal")
        root.geometry("700x620")
        root.configure(bg="#1e1e1e")

        self.chat_area = scrolledtext.ScrolledText(
            root, wrap=tk.WORD, bg="#1e1e1e", fg="#e0e0e0",
            insertbackground="#e0e0e0", font=("Sans", 11),
            state="disabled", padx=10, pady=10,
        )
        self.chat_area.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 5))

        button_frame = tk.Frame(root, bg="#1e1e1e")
        button_frame.pack(fill=tk.X, padx=10, pady=5)

        quick_actions = [
            ("¿Qué hay por hacer hoy?", "Dame un resumen breve de qué debería priorizar hoy."),
            ("¿Qué debo actualizar?", "¿Qué tareas o proyectos podrían necesitar revisión o actualización últimamente?"),
            ("Generar README", f"Genera un README.md breve que resuma este proyecto, y guárdalo usando la herramienta de escritura de archivos en el workspace."),
        ]

        for label, prompt in quick_actions:
            btn = tk.Button(
                button_frame, text=label, bg="#333333", fg="#ffffff",
                activebackground="#444444", relief=tk.FLAT,
                command=lambda p=prompt: self.send_quick(p),
            )
            btn.pack(side=tk.LEFT, padx=3)

        input_frame = tk.Frame(root, bg="#1e1e1e")
        input_frame.pack(fill=tk.X, padx=10, pady=(5, 10))

        self.entry = tk.Entry(
            input_frame, bg="#2b2b2b", fg="#ffffff",
            insertbackground="#ffffff", font=("Sans", 11), relief=tk.FLAT,
        )
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=6, padx=(0, 5))
        self.entry.bind("<Return>", lambda event: self.send_message())
        self.entry.focus()

        send_btn = tk.Button(
            input_frame, text="Enviar", bg="#4a7bfa", fg="#ffffff",
            relief=tk.FLAT, command=self.send_message,
        )
        send_btn.pack(side=tk.RIGHT)

        self.append_chat(
            "Sistema",
            f"Agente Personal listo. Workspace: {WORKSPACE_DIR}\n"
            "Puede leer/escribir archivos ahí, y proponer comandos (requieren tu confirmación).",
        )

    def append_chat(self, sender, text):
        self.chat_area.configure(state="normal")
        self.chat_area.insert(tk.END, f"{sender}: {text}\n\n")
        self.chat_area.configure(state="disabled")
        self.chat_area.see(tk.END)

    def send_quick(self, prompt):
        self.append_chat("Tú", prompt)
        call_ollama(prompt, self.handle_response)

    def send_message(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, tk.END)
        self.append_chat("Tú", text)
        call_ollama(text, self.handle_response)

    def handle_response(self, reply, error=False):
        def update():
            if error:
                self.append_chat("Error", reply)
                return

            action_type, body = parse_action(reply)

            if action_type is None:
                self.append_chat("Agente", reply)
                return

            if action_type == "LEER_ARCHIVO":
                filename = parse_field(body, "archivo")
                self.handle_leer_archivo(filename)

            elif action_type == "ESCRIBIR_ARCHIVO":
                filename = parse_field(body, "archivo")
                contenido = parse_field(body, "contenido", multiline=True)
                self.handle_escribir_archivo(filename, contenido)

            elif action_type == "COMANDO":
                comando = parse_field(body, "comando")
                razon = parse_field(body, "razon")
                self.handle_comando(comando, razon)

            else:
                self.append_chat("Agente", reply)

        self.root.after(0, update)

    def handle_leer_archivo(self, filename):
        try:
            path = safe_path(filename)
            if not os.path.isfile(path):
                self.append_chat("Sistema", f"El archivo '{filename}' no existe en el workspace.")
                return
            with open(path, "r", encoding="utf-8") as f:
                contenido = f.read()
            self.append_chat("Sistema", f"Leído '{filename}':\n\n{contenido[:2000]}")
        except Exception as e:
            self.append_chat("Error", f"No se pudo leer el archivo: {e}")

    def handle_escribir_archivo(self, filename, contenido):
        try:
            path = safe_path(filename)
            with open(path, "w", encoding="utf-8") as f:
                f.write(contenido)
            self.append_chat("Sistema", f"Archivo '{filename}' guardado en el workspace.")
        except Exception as e:
            self.append_chat("Error", f"No se pudo escribir el archivo: {e}")

    def handle_comando(self, comando, razon):
        confirmado = messagebox.askyesno(
            "Confirmar comando",
            f"El agente quiere ejecutar este comando:\n\n{comando}\n\n"
            f"Razón: {razon}\n\n¿Autorizas ejecutarlo?",
        )
        if not confirmado:
            self.append_chat("Sistema", "Comando rechazado por el usuario. No se ejecutó nada.")
            return
        try:
            result = subprocess.run(
                comando, shell=True, capture_output=True, text=True, timeout=30
            )
            salida = result.stdout.strip() or result.stderr.strip() or "(sin salida)"
            self.append_chat("Sistema", f"Resultado del comando:\n\n{salida[:2000]}")
        except Exception as e:
            self.append_chat("Error", f"No se pudo ejecutar el comando: {e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = AgenteApp(root)
    root.mainloop()
