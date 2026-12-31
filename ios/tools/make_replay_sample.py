"""振り返りの見本 replay_sample.bin を、実際の物理の 1 投（シード 2、吸い込みの 0.3 秒後に合わせる）から作る。

    python ios/tools/make_replay_sample.py
"""

from pathlib import Path

from theawase.game.replay import ReplayRecorder
from theawase.game.session import GameSession, Phase


def play(seed: int = 2, delay: float = 0.3) -> tuple[GameSession, ReplayRecorder]:
    s, rec = GameSession(seed=seed), ReplayRecorder()
    while s.phase is not Phase.RESULT:
        cap = [e.t for e in s.world.events if e.kind == "capture"]
        lift = min(max((s.world.t - cap[0] - delay) * 3.0, 0.0), 0.35) if cap else 0.0
        s.update(1 / 60, s.rest_angle + lift)
        rec.feed(s)
        assert s.world.t < 60
    return s, rec


if __name__ == "__main__":
    s, rec = play()
    data = rec.encode(s)
    Path(__file__).with_name("replay_sample.bin").write_bytes(data)
    print(s.result.title, len(data), "バイト")
