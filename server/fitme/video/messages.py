"""When the capture is no good: say what is wrong and what to redo.

Each fault code gets one sentence of diagnosis and one of instruction — the app shows
them as the re-capture guidance (task 2.3). Terse on purpose; translated strings go
through the same keys.
"""

from __future__ import annotations

GUIDANCE = {
    "VIDEO_UNREADABLE": (
        "The video could not be opened.",
        "Please record again and keep the clip as an MP4 or MOV."),
    "TOO_SHORT": (
        "The clip is too short to cover a full turn.",
        "Slowly turn all the way around once — aim for 6 to 12 seconds."),
    "BLURRY": (
        "The video is blurry.",
        "Hold the phone steady, or lean it against something while you turn."),
    "OVEREXPOSED": (
        "The video is washed out — too bright.",
        "Turn away from bright windows or lights and record again."),
    "UNDEREXPOSED": (
        "The video is too dark.",
        "Move to a brighter room, or turn on more lights, and record again."),
    "FRAMING_HEAD_CUT": (
        "The top of your head is outside the frame.",
        "Move the phone further back or tilt it up so your whole body fits."),
    "FRAMING_FEET_CUT": (
        "Your feet are outside the frame.",
        "Move the phone further back so you are visible from head to toe."),
    "FRAMING_TOO_SMALL": (
        "You are too small in the frame.",
        "Move the camera closer — you should fill most of the height of the video."),
    "MULTIPLE_PEOPLE": (
        "More than one person is visible.",
        "Record alone, with an empty background behind you."),
    "NO_PERSON": (
        "No person was found in the video.",
        "Stand in the middle of the frame, facing the camera at the start."),
    "COVERAGE_INCOMPLETE": (
        "The video does not cover a full turn.",
        "Face the camera at the start and turn slowly all the way around until you face it "
        "again, standing like a scarecrow with your arms slightly away from your body."),
}


def recapture(codes: list[str]) -> list[dict]:
    """The guidance list the app shows after a rejection."""
    out = []
    for code in codes:
        problem, instruction = GUIDANCE.get(code, ("The capture was not accepted.",
                                                  "Please record it again."))
        out.append({"code": code, "problem": problem, "instruction": instruction})
    return out
