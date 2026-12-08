from dataclasses import dataclass

from recordings.interviews import Interview


@dataclass(frozen=True)
class ExcerptWindow:
    start_tick: int
    end_tick: int

    @property
    def ticks(self) -> int:
        return self.end_tick - self.start_tick


def select_excerpt(interview: Interview, start_tick: int, end_tick: int) -> ExcerptWindow:
    if type(start_tick) is not int or type(end_tick) is not int:
        raise ValueError('excerpt boundaries must be integers')
    if not 0 <= start_tick < end_tick <= interview.ticks:
        raise ValueError(f'excerpt must satisfy 0 <= start_tick < end_tick <= {interview.ticks}')
    return ExcerptWindow(start_tick, end_tick)
