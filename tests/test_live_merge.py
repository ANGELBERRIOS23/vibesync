"""Sync en vivo nivel GitHub: ediciones concurrentes se fusionan, no se pisan."""
from vibesync import live_sync


def test_merge3_fusiona_limpio_y_marca_conflicto():
    base = "a\nb\nc\n"
    # cambios en líneas DISTINTAS → ambos sobreviven
    text, _ = live_sync._merge3(base, "a\nB\nc\n", "a\nb\nC\n")
    assert "B" in text and "C" in text
    # cambios en la MISMA línea → conflicto con marcadores (no se pierde nada)
    text2, conflict2 = live_sync._merge3(base, "a\nX\nc\n", "a\nY\nc\n")
    assert conflict2 and "X" in text2 and "Y" in text2 and "<<<<<<<" in text2


def test_apply_no_sobrescribe_fusiona(tmp_path, monkeypatch):
    monkeypatch.setattr(live_sync, "WORKDIR", str(tmp_path))
    monkeypatch.setattr(live_sync, "MODE", "live")
    live_sync._known.clear(); live_sync._base.clear()
    f = tmp_path / "foo.txt"
    f.write_text("linea1\nlinea2\nlinea3\n")
    live_sync._remember("foo.txt", "linea1\nlinea2\nlinea3\n")     # base sincronizada
    f.write_text("linea1\nlinea2\nMIA\n")                          # YO edito la línea 3
    # llega del host un cambio en la línea 1 (no solapa con el mío)
    live_sync._apply({"files": {"foo.txt": "REMOTA\nlinea2\nlinea3\n"}, "version": 2})
    out = f.read_text()
    assert "MIA" in out and "REMOTA" in out          # ambos cambios → NADIE sobrescribió


def test_apply_modo_safe_no_toca_lo_local(tmp_path, monkeypatch):
    monkeypatch.setattr(live_sync, "WORKDIR", str(tmp_path))
    monkeypatch.setattr(live_sync, "MODE", "safe")
    live_sync._known.clear(); live_sync._base.clear()
    f = tmp_path / "bar.txt"
    f.write_text("base\n"); live_sync._remember("bar.txt", "base\n")
    f.write_text("mi edicion\n")                                   # edición local
    live_sync._apply({"files": {"bar.txt": "version remota\n"}, "version": 2})
    assert f.read_text() == "mi edicion\n"            # safe: no la pisa
