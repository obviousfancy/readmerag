#!/usr/bin/env python3
"""
ai: unified entry point for all local agent tools.

Usage:
  ai --help                      Show this help with all available subcommands
  ai readme [path]                Analyze a project and generate its README with local AI
  ai memory status                Show how many items are stored in memory
  ai memory search ...             Search the RAG memory
  ai memory list ...               List contents of a collection
  ai memory delete ...              Delete a specific item
  ai memory clear ...                Wipe an entire collection

Each subcommand has its own help, e.g.:
  ai readme --help
  ai memory --help
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from commands import readme, memory

AVAILABLE_COMMANDS = [readme, memory]


def main():
    parser = argparse.ArgumentParser(
        prog="ai",
        description="Local AI tools: project analysis, RAG memory, and more to come.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for module in AVAILABLE_COMMANDS:
        module.add_subparser(subparsers)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
