#!/usr/bin/env python3
"""
memoria-agente: CLI para inspeccionar y gestionar la memoria RAG (ChromaDB)
compartida entre el CLI de proyectos y (en el futuro) el agente de vida personal.

Uso:
  memoria-agente estado                     # cuenta elementos por colección
  memoria-agente buscar proyectos "I2C"     # busca en una colección
  memoria-agente buscar vida_personal "..."
  memoria-agente listar proyectos           # lista todo lo guardado (resumido)
  memoria-agente borrar proyectos <id>      # borra un elemento por su ID
  memoria-agente limpiar proyectos          # borra TODO el contenido de una colección (pide confirmación)
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.expanduser("~/Documents/Agent/memoria_rag"))
from memoria_rag import _client, COLECCIONES, buscar_memoria, contar


def cmd_estado(args):
    print("Estado de la memoria RAG:\n")
    for c in COLECCIONES:
        print(f"  {c}: {contar(c)} elementos guardados")


def cmd_buscar(args):
    resultados = buscar_memoria(args.coleccion, args.query, n=args.n)
    if not resultados:
        print("Sin resultados.")
        return
    for i, r in enumerate(resultados, 1):
        print(f"\n[{i}] Metadata: {r['metadata']}")
        print(f"    Texto: {r['texto'][:300]}{'...' if len(r['texto']) > 300 else ''}")


def cmd_listar(args):
    col = _client.get_or_create_collection(name=args.coleccion)
    total = col.count()
    if total == 0:
        print(f"La colección '{args.coleccion}' está vacía.")
        return
    datos = col.get()
    for doc_id, doc, meta in zip(datos["ids"], datos["documents"], datos["metadatas"]):
        print(f"\nID: {doc_id}")
        print(f"Metadata: {meta}")
        print(f"Texto: {doc[:200]}{'...' if len(doc) > 200 else ''}")


def cmd_borrar(args):
    col = _client.get_or_create_collection(name=args.coleccion)
    col.delete(ids=[args.id])
    print(f"Elemento '{args.id}' borrado de '{args.coleccion}'.")


def cmd_limpiar(args):
    confirmar = input(
        f"Esto borrará TODO el contenido de la colección '{args.coleccion}'. ¿Confirmas? [s/N]: "
    ).strip().lower()
    if confirmar != "s":
        print("Cancelado.")
        return
    _client.delete_collection(name=args.coleccion)
    _client.get_or_create_collection(name=args.coleccion)  # la vuelve a crear vacía
    print(f"Colección '{args.coleccion}' vaciada.")


def main():
    parser = argparse.ArgumentParser(description="Gestión de memoria RAG del agente personal.")
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("estado", help="Muestra cuántos elementos hay en cada colección")

    p_buscar = sub.add_parser("buscar", help="Busca en una colección por similitud semántica")
    p_buscar.add_argument("coleccion", choices=COLECCIONES)
    p_buscar.add_argument("query", help="Texto de búsqueda")
    p_buscar.add_argument("--n", type=int, default=3, help="Cuántos resultados mostrar")

    p_listar = sub.add_parser("listar", help="Lista todo el contenido de una colección")
    p_listar.add_argument("coleccion", choices=COLECCIONES)

    p_borrar = sub.add_parser("borrar", help="Borra un elemento por su ID")
    p_borrar.add_argument("coleccion", choices=COLECCIONES)
    p_borrar.add_argument("id", help="ID del elemento a borrar (visible con 'listar')")

    p_limpiar = sub.add_parser("limpiar", help="Borra TODO el contenido de una colección")
    p_limpiar.add_argument("coleccion", choices=COLECCIONES)

    args = parser.parse_args()

    comandos = {
        "estado": cmd_estado,
        "buscar": cmd_buscar,
        "listar": cmd_listar,
        "borrar": cmd_borrar,
        "limpiar": cmd_limpiar,
    }
    comandos[args.comando](args)


if __name__ == "__main__":
    main()
