"""Pantalla de uso de la TUI: tokens por día, modelo y carpeta (ver `uso.py`)."""

from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Footer, Static

from zeroagents import uso

RANGOS = (7, 14, 30)


def css(c: dict) -> str:
    return f"""
    UsoScreen {{ align: center middle; }}
    #uso {{ width: 104; max-width: 100%; height: auto; max-height: 90%; padding: 1 2;
            border: round {c['accent']}; border-title-color: {c['accent']}; background: {c['bg']}; }}
    #uso Static {{ width: auto; }}
    """


class UsoScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape,q,u", "salir", "Cerrar"), Binding("d", "rango", "7 / 14 / 30 días")]

    def __init__(self) -> None:
        super().__init__()
        self.dias = 14

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="uso"):
            yield Static("Sumando… la primera vez se leen todos los registros.", id="uso-texto", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self.cargar()

    @work(thread=True, exclusive=True)
    def cargar(self) -> None:
        dias = self.dias
        try:
            texto = uso.texto(uso.resumen(uso.actualizar(), dias))
        except OSError as exc:
            texto = f"No he podido leer los registros: {exc}"
        self.app.call_from_thread(self.pintar, dias, texto)

    def pintar(self, dias: int, texto: str) -> None:
        if self.is_mounted and dias == self.dias:
            self.query_one("#uso").border_title = f"uso · {dias} días"
            self.query_one("#uso-texto", Static).update(texto)

    def action_rango(self) -> None:
        self.dias = RANGOS[(RANGOS.index(self.dias) + 1) % len(RANGOS)]
        self.cargar()

    def action_salir(self) -> None:
        self.dismiss(None)
