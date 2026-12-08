from dataclasses import dataclass

from recordings.interviews import load_interview
from recordings.revisions import load_recording_revision


@dataclass(frozen=True)
class RecordingOrigin:
    revision_id: str
    interview_id: str
    interview_title: str
    transcript: str
    start_tick: int
    end_tick: int
    ticks: int


def get_recording_origin(db, revision_id: str) -> RecordingOrigin:
    revision = load_recording_revision(db, revision_id)
    original = load_interview(db, revision.interview_id)
    return RecordingOrigin(revision.revision_id, original.interview_id, original.title,
                           original.transcript, revision.start_tick, revision.end_tick,
                           revision.ticks)
