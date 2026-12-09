"""Quita el razonamiento («<think>…</think>») del texto que ve el operador.

Con el razonamiento activado (NEMOTEL_ASISTENTE_RAZONAR=1), Ollama lo separa de la respuesta, y
qwen3.5 tampoco lo escribe si está desactivado. Pero algunos modelos (p. ej. lfm2.5 con el razonamiento desactivado) lo escriben
dentro del texto. Este filtro lo elimina, también en streaming, donde una etiqueta puede llegar
partida entre dos trozos («<thi» + «nk>»).
"""

ABRE, CIERRA = "<think>", "</think>"


class FiltroPensamiento:
    def __init__(self):
        self._dentro = False
        self._pendiente = ""  # posible comienzo de etiqueta que aún no se puede decidir
        self._tras_cierre = False  # se acaba de cerrar un razonamiento: se omiten los saltos de línea

    def _fuera(self, texto: str) -> str:
        if self._tras_cierre:
            texto = texto.lstrip("\n")
            self._tras_cierre = not texto
        return texto

    def __call__(self, trozo: str) -> str:
        texto = self._pendiente + trozo
        self._pendiente = ""
        salida = []
        while texto:
            etiqueta = CIERRA if self._dentro else ABRE
            pos = texto.find(etiqueta)
            if pos >= 0:
                if not self._dentro:
                    salida.append(self._fuera(texto[:pos]))
                texto = texto[pos + len(etiqueta) :]
                self._dentro = not self._dentro
                self._tras_cierre = not self._dentro
                continue
            # Sin etiqueta completa: se guarda un final que pueda ser el principio de una
            corte = len(texto)
            for n in range(min(len(etiqueta) - 1, len(texto)), 0, -1):
                if etiqueta.startswith(texto[-n:]):
                    corte = len(texto) - n
                    break
            if not self._dentro:
                salida.append(self._fuera(texto[:corte]))
            self._pendiente = texto[corte:]
            break
        return "".join(salida)

    def final(self) -> str:
        """Al terminar: lo pendiente era texto normal (si no estábamos dentro de un razonamiento)."""
        resto, self._pendiente = self._pendiente, ""
        return "" if self._dentro else self._fuera(resto)


def sin_pensamiento(texto: str) -> str:
    f = FiltroPensamiento()
    return (f(texto) + f.final()).strip()
