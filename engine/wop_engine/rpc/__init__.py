"""Camada RPC: registro de métodos, validação de parâmetros e despacho JSON-RPC 2.0.

A interface só consegue chamar métodos registrados aqui; qualquer outro nome é rejeitado.
"""

from .dispatcher import dispatch, dispatch_line
from .registry import method, registered_methods

# Módulos de métodos: importados aqui para que se registrem.
from . import methods_apps, methods_cleanup, methods_drivers, methods_metrics, methods_perf, methods_plan, methods_optimize,methods_processes, methods_report, methods_scan, methods_services, methods_startup, methods_storage, methods_system  # noqa: E402,F401

__all__ = ["dispatch", "dispatch_line", "method", "registered_methods"]
