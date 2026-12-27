"""Mira el reproductor una vez por segundo y avisa los cambios (plugins, MPRIS)."""
import threading
import time
import traceback

listeners = []                  # funciones (evento, estado)


def start(api, emit):
    def run():
        track, playing = 0, False
        while True:
            time.sleep(1)
            try:
                st = api.state()
                events = []
                if st.get("id", 0) != track:
                    track = st.get("id", 0)
                    events.append("track")
                if bool(st.get("playing")) != playing:
                    playing = not playing
                    events.append("play" if playing else "pause")
                for e in events:
                    emit(e, state=dict(st))
                for f in listeners:
                    f(events, st)
            except Exception:
                traceback.print_exc()
    threading.Thread(target=run, daemon=True).start()
