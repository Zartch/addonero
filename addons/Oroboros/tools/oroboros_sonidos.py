"""Sonidos de los grandes premios: los fabrica desde cero, con aire de consola de 8 bits.

Todo es síntesis propia (ondas cuadradas, triangulares y ruido): no se copia audio de ningún juego.
Escribe en Oroboros/Sonidos/ los .ogg que toca Oroboros/Sonido.lua. Para cambiar uno, basta con poner
otro archivo con el mismo nombre (y reiniciar el juego: /reload no ve archivos nuevos).

    python tools/oroboros_sonidos.py            # los genera todos (hace falta ffmpeg)
    python tools/oroboros_sonidos.py --wav      # los deja en .wav, sin ffmpeg (para oírlos)
"""
import argparse
import os
import shutil
import subprocess
import tempfile
import wave

import numpy as np

SR = 44100
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def freq(note, shift=0):
    """«A4», «G#5», «Bb3» → hercios. shift: semitonos de más."""
    name, octave = note[:-1], int(note[-1])
    n = SEMI[name[0]] + (1 if "#" in name else 0) - (1 if "b" in name else 0)
    return 440.0 * 2 ** ((n - 9 + shift) / 12 + (octave - 4))


def _phase(f, secs):
    """Fase acumulada de una nota; f puede ser un número o una curva (para los barridos)."""
    f = np.asarray(f, dtype=float)
    n = f.size if f.ndim else int(round(secs * SR))     # una curva manda con su propio largo
    return np.cumsum(np.broadcast_to(f, (n,))) / SR if n else np.zeros(0)


def square(f, secs, duty=0.5):
    return np.where(_phase(f, secs) % 1.0 < duty, 1.0, -1.0)


def triangle(f, secs):
    return 2.0 * np.abs(2.0 * (_phase(f, secs) % 1.0) - 1.0) - 1.0


def noise(secs, hold=1, seed=7):
    """Ruido de consola: cada valor se repite hold muestras (más hold, más grave)."""
    n = int(round(secs * SR))
    r = np.random.default_rng(seed).uniform(-1, 1, n // hold + 1)
    return np.repeat(r, hold)[:n]


def env(x, attack=0.004, release=0.03, decay=None):
    """Quita los chasquidos del principio y del final; decay: caída exponencial (campana, golpe)."""
    n = len(x)
    if n == 0:
        return x
    e = np.ones(n)
    a, r = min(n, int(attack * SR)), min(n, int(release * SR))
    if a:
        e[:a] = np.linspace(0, 1, a)
    if r:
        e[-r:] *= np.linspace(1, 0, r)
    if decay:
        e *= np.exp(-np.arange(n) / (decay * SR))
    return x * e


def seq(notes, step, wave_fn=square, shift=0, gap=0.12, **kw):
    """Una línea de notas: «E5:2 A5:2 -:4» (nota:duración en pasos; «-» es silencio)."""
    out = []
    for tok in notes.split():
        name, _, dur = tok.partition(":")
        secs = step * int(dur or 1)
        n = int(round(secs * SR))
        if name == "-":
            out.append(np.zeros(n))
            continue
        on = secs * (1 - gap)
        tone = env(wave_fn(freq(name, shift), on, **kw))
        out.append(np.concatenate([tone, np.zeros(max(0, n - len(tone)))])[:n])
    return np.concatenate(out) if out else np.zeros(0)


def mix(*parts):
    n = max(len(p) for p in parts)
    out = np.zeros(n)
    for p in parts:
        out[:len(p)] += p
    return out


def level(x, peak):
    m = np.max(np.abs(x)) if len(x) else 0
    return x * (peak / m) if m else x


# ---------------------------------------------------------------------------
# La música: 16 compases en la menor, cuatro voces (melodía, arpegio, bajo y batería). Los pasos son semicorcheas.
# ---------------------------------------------------------------------------
BARS = 16
STEPS = 16          # semicorcheas por compás
CHORDS = ["Am", "Am", "F", "F", "C", "C", "G", "E", "Dm", "Am", "Dm", "Am", "F", "G", "Am", "E"]
TONES = {"Am": ("A", "C", "E"), "F": ("F", "A", "C"), "C": ("C", "E", "G"), "G": ("G", "B", "D"),
         "E": ("E", "G#", "B"), "Dm": ("D", "F", "A")}
LEAD = [
    "E5:2 A5:2 E5:2 C5:2 E5:4 A4:2 C5:2",
    "E5:2 A5:2 B5:2 C6:2 B5:4 A5:4",
    "F5:2 A5:2 F5:2 C5:2 F5:4 A4:2 C5:2",
    "F5:2 A5:2 C6:2 A5:2 G5:4 F5:4",
    "E5:2 G5:2 E5:2 C5:2 E5:4 G4:2 C5:2",
    "E5:2 G5:2 C6:2 G5:2 E5:4 D5:4",
    "D5:2 G5:2 D5:2 B4:2 D5:4 G5:4",
    "E5:2 G#5:2 B5:2 E6:2 D6:2 B5:2 G#5:2 E5:2",
    "D5:4 F5:4 A5:4 F5:2 D5:2",
    "C5:4 E5:4 A5:6 -:2",
    "D5:2 F5:2 A5:2 D6:2 C6:4 A5:4",
    "A5:2 E5:2 C5:2 E5:2 A5:6 -:2",
    "F5:2 F5:2 A5:2 C6:2 F6:4 C6:4",
    "G5:2 G5:2 B5:2 D6:2 G6:4 D6:4",
    "A5:2 C6:2 E6:2 C6:2 A5:2 E5:2 C5:2 E5:2",
    "E5:2 E5:2 G#5:2 B5:2 E6:8",
]


def _drums(step):
    """Un compás: bombo en 1 y 3, caja en 2 y 4, plato en cada corchea."""
    bar = np.zeros(int(round(step * STEPS * SR)))

    def put(at, snd):
        i = int(round(at * step * SR))
        bar[i:i + len(snd)] += snd[:len(bar) - i]

    kick_len = 0.11
    kick = env(np.sin(2 * np.pi * _phase(np.linspace(150, 45, int(kick_len * SR)), kick_len)), decay=0.05) * 0.9
    snare = env(noise(0.09, hold=3), decay=0.03) * 0.55
    hat = env(noise(0.025, hold=1, seed=3), decay=0.008) * 0.22
    for s in (0, 8):
        put(s, kick)
    for s in (4, 12):
        put(s, snare)
    for s in range(0, STEPS, 2):
        put(s, hat)
    return bar


def music(bpm=150, shift=0):
    """La pista entera, lista para sonar en bucle: dura exactamente 16 compases."""
    step = 60.0 / bpm / 4
    lead = seq(" ".join(LEAD), step, square, shift, duty=0.5)
    bass_bars, arp_bars = [], []
    for ch in CHORDS:
        a, b, c = TONES[ch]
        low = 2 if a in ("A", "B", "G") else 3
        bass_bars.append(" ".join(f"{a}{low + (i % 2)}:2" for i in range(8)))
        arp_bars.append(" ".join(f"{n}4:1" for n in (a, b, c, b) * 4))
    bass = seq(" ".join(bass_bars), step, triangle, shift, gap=0.25)
    arp = seq(" ".join(arp_bars), step, square, shift, gap=0.3, duty=0.25)
    drums = np.tile(_drums(step), BARS)
    n = int(round(step * STEPS * SR)) * BARS
    out = mix(lead * 0.30, arp * 0.10, bass * 0.42, drums * 0.5)
    return level(np.concatenate([out, np.zeros(max(0, n - len(out)))])[:n], 0.5)


# ---------------------------------------------------------------------------
# Los efectos
# ---------------------------------------------------------------------------
def fx_salida():
    """El semáforo: tres pitidos graves y uno largo y agudo."""
    low = np.concatenate([env(square(440, 0.16)), np.zeros(int(0.24 * SR))])
    return np.concatenate([low, low, low, env(square(880, 0.6), release=0.15)])


def fx_calentamiento():
    return seq("C5 E5 G5:2", 0.07)


def fx_fallo():
    """Una sola planta: golpe seco que se hunde."""
    n = 0.45
    drop = square(np.linspace(190, 45, int(n * SR)), n, duty=0.5)
    return env(mix(drop * 0.7, noise(n, hold=14) * 0.6), decay=0.14)


def fx_poco():
    """Dos o tres: la monedita de siempre."""
    return np.concatenate([env(square(freq("B5"), 0.06)), env(square(freq("E6"), 0.2), decay=0.09)])


def fx_notbad():
    """Cuatro o cinco: arpegio que sube."""
    return np.concatenate([seq("C5 E5 G5", 0.065), env(square(freq("C6"), 0.3), decay=0.12)])


def fx_wow():
    """Seis o más: subida de dos octavas y brillo arriba."""
    run = seq("C5 E5 G5 C6 E6 G6", 0.05, duty=0.25)
    trill = seq("C7 G6 C7 G6 C7 G6", 0.045, duty=0.25)
    return np.concatenate([run, trill, env(square(freq("C7"), 0.35, duty=0.25), decay=0.14)])


def fx_vuelta():
    return np.concatenate([env(square(freq("E6"), 0.08)), env(square(freq("B6"), 0.3), decay=0.11)])


def fx_rapida():
    """La mejor vuelta del gran premio hasta ahora."""
    return np.concatenate([seq("E5 G#5 B5 E6 G#6 B6", 0.045), env(square(freq("E7"), 0.4, duty=0.25), decay=0.16)])


def fx_ultima():
    """Campana de última vuelta: cuatro toques."""
    hit = env(mix(square(freq("A6"), 0.24, duty=0.25), square(freq("E7"), 0.24, duty=0.25) * 0.5), decay=0.07)
    return np.concatenate([hit] * 4)


def fx_meta():
    """Bandera a cuadros: fanfarria corta a dos voces."""
    top = seq("C5:1 C5:1 C5:1 E5:2 G5:2 C6:6", 0.11)
    low = seq("E4:1 E4:1 E4:1 G4:2 C5:2 E5:6", 0.11, duty=0.25)
    return mix(top, low * 0.6)


def fx_record():
    """Récord: la fanfarria, más larga y con remate."""
    top = seq("C5:1 C5:1 C5:1 E5:2 G5:2 C6:3 G5:1 C6:1 E6:1 G6:2 E6:1 G6:1 C7:8", 0.11)
    low = seq("E4:1 E4:1 E4:1 G4:2 C5:2 E5:3 C5:1 E5:1 G5:1 C6:2 G5:1 C6:1 E6:8", 0.11, duty=0.25)
    bass = seq("C3:4 C3:4 G2:4 C3:4 C3:8", 0.11, triangle)
    return mix(top, low * 0.6, bass * 0.8)


def fx_abandono():
    """Gran premio dejado a medias: cuatro notas que bajan, la última temblando."""
    notes = seq("G4:3 F#4:3 F4:3", 0.1, gap=0.05)
    n = 0.7
    wobble = freq("E4") * (1 + 0.02 * np.sin(2 * np.pi * 6 * np.arange(int(n * SR)) / SR))
    return np.concatenate([notes, env(square(wobble, n), release=0.3)])


def fx_sector(kind):
    """Sector cerrado: morado (récord) sube brillante, verde sube, amarillo baja."""
    notes = {"morado": "E6 G#6 B6 E7:3", "verde": "C6 E6:3", "amarillo": "E5 C5:3"}[kind]
    return lambda: seq(notes, 0.06, duty=0.25 if kind == "morado" else 0.5)


def fx_combo(n):
    """Combo de n paradas: dos notas, cada vez más agudas."""
    return lambda: np.concatenate([env(square(freq("G5", 2 * (n - 2)), 0.05, duty=0.25)),
                                   env(square(freq("C6", 2 * (n - 2)), 0.16, duty=0.25), decay=0.07)])


def fx_combo_roto():
    n = 0.3
    return env(square(np.linspace(freq("C5"), freq("C4"), int(n * SR)), n, duty=0.25), decay=0.12)


# nombre del archivo → (función, volumen de pico). Las mismas claves que Sonido.ARCHIVOS en Oroboros/Sonido.lua.
EFFECTS = {
    "salida": (fx_salida, 0.55), "calentamiento": (fx_calentamiento, 0.45),
    "fallo": (fx_fallo, 0.6), "poco": (fx_poco, 0.45), "notbad": (fx_notbad, 0.5), "wow": (fx_wow, 0.55),
    "vuelta": (fx_vuelta, 0.5), "rapida": (fx_rapida, 0.55), "ultima": (fx_ultima, 0.55),
    "meta": (fx_meta, 0.6), "record": (fx_record, 0.6), "abandono": (fx_abandono, 0.5),
    "sector_morado": (fx_sector("morado"), 0.5), "sector_verde": (fx_sector("verde"), 0.45),
    "sector_amarillo": (fx_sector("amarillo"), 0.45),
    "combo2": (fx_combo(2), 0.4), "combo3": (fx_combo(3), 0.4), "combo4": (fx_combo(4), 0.4), "combo5": (fx_combo(5), 0.4),
    "combo_roto": (fx_combo_roto, 0.4),
}
MUSIC = {
    "musica": lambda: music(150, 0),            # la carrera
    "musica_final": lambda: music(176, 2),      # la última vuelta: más rápida y un tono más arriba
}


def build():
    """Todas las pistas: { nombre: muestras entre -1 y 1 }."""
    out = {k: level(fn(), peak) for k, (fn, peak) in EFFECTS.items()}
    out.update({k: fn() for k, fn in MUSIC.items()})
    return out


def write_wav(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("--out", default=os.path.join(here, "..", "Oroboros", "Sonidos"))
    ap.add_argument("--wav", action="store_true", help="dejar .wav en vez de .ogg (no hace falta ffmpeg)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not a.wav and not ffmpeg:
        raise SystemExit("Hace falta ffmpeg para los .ogg (o usa --wav).")
    with tempfile.TemporaryDirectory() as tmp:
        for name, x in build().items():
            if a.wav:
                write_wav(os.path.join(a.out, name + ".wav"), x)
            else:
                src = os.path.join(tmp, name + ".wav")
                write_wav(src, x)
                subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", src, "-c:a", "libvorbis", "-q:a", "4",
                                os.path.join(a.out, name + ".ogg")], check=True)
            print(f"{name}: {len(x) / SR:.1f} s")


if __name__ == "__main__":
    main()
