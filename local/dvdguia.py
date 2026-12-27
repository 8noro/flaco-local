"""Guía de controles del DVD: se muestra hasta que alguien toca "Entendido"."""
from . import config

SEEN = config.DATA_DIR / "dvd-guia-oculta"
TITLE = "Controles del DVD"
ROWS = [("Doble clic", "Mostrar u ocultar controles"), ("Un clic", "Elegir en el menú del disco"),
        ("Flechas y Enter", "Moverte por el menú"), ("Espacio", "Reproducir / pausar"),
        ("M", "Menú del disco"), ("Re Pág / Av Pág", "Cambiar de capítulo"),
        ("F o F11", "Pantalla completa"), ("Esc", "Volver")]

def pending():
    return not SEEN.exists()

def done():
    try:
        SEEN.parent.mkdir(parents=True, exist_ok=True)
        SEEN.touch()
    except OSError as e:
        print("dvd: no pude guardar la guía vista", e)
