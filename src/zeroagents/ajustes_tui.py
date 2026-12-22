"""Pantalla de ajustes de la TUI: qué agentes salen y de cuáles se ven los límites de uso.
Cada casilla se guarda al momento en ~/.config/zeroagents/config.json (ver `config.py`)."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, SelectionList, Static
from textual.widgets.selection_list import Selection

from zeroagents import config
from zeroagents.adapters import ADAPTERS


def css(c: dict) -> str:
    return f"""
    AjustesScreen {{ align: center middle; }}
    #ajustes {{ width: 62; height: auto; max-height: 95%; overflow-y: auto; padding: 1 2; border: round {c['accent']}; background: {c['bg']}; }}
    #ajustes Static.titulo {{ color: {c['fg']}; text-style: bold; margin-top: 1; }}
    #ajustes Static.nota {{ color: {c['dim']}; }}
    #ajustes SelectionList {{ height: auto; border: none; background: {c['bg']}; padding: 0; }}
    """


class AjustesScreen(ModalScreen[bool]):
    BINDINGS = [Binding("escape,q,s", "salir", "Cerrar")]

    def __init__(self, c: dict) -> None:
        super().__init__()
        self.c = c

    def compose(self) -> ComposeResult:
        cfg = config.load()
        con_limites = [cls for cls in ADAPTERS.values() if cls.has_limits]
        with Vertical(id="ajustes"):
            yield Static("Ajustes", classes="titulo")
            yield Static("Espacio marca o desmarca · Tab cambia de lista · Esc cierra", classes="nota")
            yield Static("Agentes que salen en el panel", classes="titulo")
            yield SelectionList[str](
                *(Selection(cls.label, p, config.enabled(cfg, "agentes", p)) for p, cls in ADAPTERS.items()),
                id="agentes")
            yield Static("Límites de 5 h y semanales en la cabecera", classes="titulo")
            yield SelectionList[str](
                *(Selection(cls.label, cls.platform, config.enabled(cfg, "limites", cls.platform))
                  for cls in con_limites),
                id="limites")
            yield Static("Avisar al 80 % y al 95 % de un límite, y al renovarse", classes="titulo")
            yield SelectionList[str](
                *(Selection(cls.label, cls.platform, config.enabled(cfg, "avisos", cls.platform))
                  for cls in con_limites),
                id="avisos")
            yield Static(str(config.config_path()), classes="nota")
        yield Footer()

    def on_selection_list_selected_changed(self, event: SelectionList.SelectedChanged) -> None:
        lista = event.selection_list
        marcados = set(lista.selected)
        opciones = [lista.get_option_at_index(i).value for i in range(lista.option_count)]
        config.set_values(lista.id, {p: p in marcados for p in opciones})

    def action_salir(self) -> None:
        self.dismiss(True)
